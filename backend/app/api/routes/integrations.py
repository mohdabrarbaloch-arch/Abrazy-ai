"""Connect, list and disconnect outside apps."""
from __future__ import annotations

from urllib.parse import urlencode

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.tools import OutboundTool, get_tool
from app.api.deps import get_current_user
from app.core.config import settings
from app.core.db import get_db
from app.core.security import create_signed_value, read_signed_value
from app.models import Integration, User
from app.schemas import IntegrationOut
from app.services import integrations as svc
from app.services.integrations import PROVIDERS, IntegrationError

router = APIRouter(prefix="/integrations", tags=["integrations"])


def _provider(provider: str) -> svc.Provider:
    p = PROVIDERS.get(provider.lower())
    if p is None:
        raise HTTPException(status_code=404, detail="This app is not available yet.")
    return p


def _tools(p: svc.Provider, enabled: set[str]) -> list[dict]:
    out = []
    for name in p.tools:
        t = get_tool(name)
        if t:
            out.append({"id": name, "name": name.replace("_", " ").capitalize(), "description": t.description,
                        "category": "needs approval" if isinstance(t, OutboundTool) else "reading", "enabled": name in enabled})
    return out


@router.get("", response_model=list[IntegrationOut])
async def list_integrations(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return (await db.execute(select(Integration).where(Integration.user_id == user.id))).scalars().all()


@router.get("/catalog")
async def catalog(user: User = Depends(get_current_user)):
    """Apps that really work, and how each can be connected on this server."""
    return {"providers": [
        {"id": p.id, "name": p.name, "tool_count": len(p.tools), "oauth": p.oauth_ready,
         "token_label": p.token_label, "token_help": p.token_help}
        for p in PROVIDERS.values()
    ]}


@router.get("/connected")
async def get_connected(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(
        select(Integration).where(Integration.user_id == user.id, Integration.status == "active")
    )).scalars().all()
    items = [{
        "provider": i.provider, "status": i.status, "account": (i.meta or {}).get("account"),
        "total_tools": len(PROVIDERS[i.provider].tools), "enabled_tools": len(i.enabled_tools or []),
        "connected_at": i.created_at.isoformat() if i.created_at else None,
    } for i in rows if i.provider in PROVIDERS]
    return {"integrations": items, "total": len(items)}


class ConnectIn(BaseModel):
    api_key: str = Field(min_length=8, max_length=4096)


@router.post("/{provider}/connect")
async def connect_with_token(provider: str, body: ConnectIn, user: User = Depends(get_current_user),
                             db: AsyncSession = Depends(get_db)):
    """Connect with a token. It is checked with the provider before anything is saved."""
    p = _provider(provider)
    if not p.token_label:
        raise HTTPException(status_code=422, detail=f"{p.name} can only be connected by signing in.")
    token = body.api_key.strip()
    try:
        account = await svc.verify_token(p.id, token)
    except IntegrationError as e:
        raise HTTPException(status_code=422, detail=str(e))
    integ = await svc.save(db, user.id, p.id, token=token, account=account)
    return {"ok": True, "provider": p.id, "status": "active", "account": account,
            "enabled_count": len(integ.enabled_tools), "total_tools": len(p.tools)}


@router.get("/{provider}/connect")
async def connect_with_oauth(provider: str, user: User = Depends(get_current_user)):
    p = _provider(provider)
    if not p.oauth_ready:
        raise HTTPException(status_code=501, detail=f"Signing in to {p.name} is not set up on this server yet.")
    state = create_signed_value("integration_state", {"provider": p.id, "uid": user.id})
    return {"url": svc.oauth_start_url(p.id, state), "state": state}


@router.get("/{provider}/callback")
async def oauth_callback(provider: str, code: str | None = Query(default=None, max_length=2048),
                         state: str | None = Query(default=None, max_length=4096),
                         error: str | None = Query(default=None, max_length=200)):
    """The provider sends the browser here. Nothing is connected yet: the page we redirect to
    finishes with the user's own login, so nobody can attach their account to someone else's."""
    p = _provider(provider)
    params = {"provider": p.id}
    params |= {"code": code, "state": state} if code and state and not error else {"error": "cancelled"}
    return RedirectResponse(url=f"{settings.FRONTEND_URL}/integrations/callback?{urlencode(params)}")


class CompleteIn(BaseModel):
    code: str = Field(min_length=1, max_length=2048)
    state: str = Field(min_length=1, max_length=4096)


@router.post("/{provider}/complete")
async def oauth_complete(provider: str, body: CompleteIn, user: User = Depends(get_current_user),
                         db: AsyncSession = Depends(get_db)):
    p = _provider(provider)
    try:
        st = read_signed_value(body.state, "integration_state")
    except ValueError:
        raise HTTPException(status_code=400, detail="This link has expired. Please connect again.")
    if st.get("uid") != user.id or st.get("provider") != p.id:
        raise HTTPException(status_code=403, detail="This connection was started from another account.")
    try:
        integ = await svc.save(db, user.id, p.id, **await svc.oauth_exchange(p.id, body.code))
    except IntegrationError as e:
        raise HTTPException(status_code=422, detail=str(e))
    return {"ok": True, "provider": p.id, "account": integ.meta.get("account")}


@router.post("/{provider}/disconnect")
@router.delete("/{provider}")
async def disconnect(provider: str, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """Forget the stored tokens. Works for any provider so old entries can be removed too."""
    rows = (await db.execute(
        select(Integration).where(Integration.user_id == user.id, Integration.provider == provider.lower())
    )).scalars().all()
    for i in rows:
        i.status, i.access_token, i.refresh_token, i.enabled_tools = "disconnected", None, None, []
    await db.commit()
    return {"ok": True, "provider": provider.lower(), "status": "disconnected"}


@router.get("/{provider}/tools")
async def get_tools(provider: str, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    p = _provider(provider)
    integ = await svc.find(db, user.id, p.id)
    active = bool(integ and integ.status == "active")
    tools = _tools(p, set(integ.enabled_tools or []) if active else set())
    return {"tools": tools, "provider": p.id, "total": len(tools),
            "enabled_count": sum(t["enabled"] for t in tools), "connected": active}


class ToolsIn(BaseModel):
    enabled_tools: list[str] = Field(max_length=100)


@router.put("/{provider}/tools")
async def update_tools(provider: str, body: ToolsIn, user: User = Depends(get_current_user),
                       db: AsyncSession = Depends(get_db)):
    p = _provider(provider)
    integ = await svc.find(db, user.id, p.id)
    if not integ or integ.status != "active":
        raise HTTPException(status_code=409, detail=f"Connect {p.name} first.")
    integ.enabled_tools = [t for t in p.tools if t in body.enabled_tools]
    await db.commit()
    return {"ok": True, "enabled_count": len(integ.enabled_tools)}
