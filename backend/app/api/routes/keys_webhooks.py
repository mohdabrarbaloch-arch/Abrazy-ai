"""API key management + inbound webhook receiver."""
from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import time

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.config import settings
from app.core.db import get_db
from app.core.security import generate_api_key, hash_api_key
from app.models import ApiKey, Integration, Task, User
from app.schemas import ApiKeyCreate, ApiKeyCreated, ApiKeyOut
from app.workers import tasks as worker_tasks

router = APIRouter(tags=["keys-webhooks"])


# --- API keys ---
@router.get("/api-keys", response_model=list[ApiKeyOut])
async def list_keys(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(select(ApiKey).where(ApiKey.user_id == user.id))).scalars().all()
    return rows


@router.post("/api-keys", response_model=ApiKeyCreated, status_code=201)
async def create_key(body: ApiKeyCreate, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    prefix, full = generate_api_key()
    key = ApiKey(user_id=user.id, prefix=prefix, key_hash=hash_api_key(full), label=body.label)
    db.add(key)
    await db.commit()
    await db.refresh(key)
    return ApiKeyCreated(id=key.id, prefix=prefix, label=key.label, key=full, created_at=key.created_at)


@router.delete("/api-keys/{key_id}")
async def delete_key(key_id: str, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    key = (await db.execute(select(ApiKey).where(ApiKey.id == key_id, ApiKey.user_id == user.id))).scalar_one_or_none()
    if not key:
        raise HTTPException(status_code=404, detail="Key not found")
    await db.delete(key)
    await db.commit()
    return {"ok": True}


# --- Inbound webhooks (audit S13) ---
# Each integration has its own secret. Senders sign the raw body:
#   X-Abrazy-Signature: sha256=<hex HMAC-SHA256(secret, body)>
# Unsigned or wrongly signed requests are rejected before anything runs.

MAX_WEBHOOK_BYTES = 256 * 1024


def sign_webhook(secret: str, body: bytes) -> str:
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


@router.post("/integrations/{integration_id}/webhook-secret")
async def rotate_webhook_secret(integration_id: str, user: User = Depends(get_current_user),
                                db: AsyncSession = Depends(get_db)):
    """Create or rotate the signing secret for one of the caller's integrations."""
    from sqlalchemy.orm.attributes import flag_modified

    integ = (await db.execute(select(Integration).where(Integration.id == integration_id,
                                                        Integration.user_id == user.id))).scalar_one_or_none()
    if integ is None:
        raise HTTPException(status_code=404, detail="Integration not found")
    secret = secrets.token_urlsafe(32)
    integ.meta = {**(integ.meta or {}), "webhook_secret": secret}
    flag_modified(integ, "meta")
    await db.commit()
    return {"url": f"{settings.BACKEND_URL}/api/webhooks/{integ.id}", "secret": secret,
            "header": "X-Abrazy-Signature: sha256=<hex HMAC-SHA256(secret, raw body)>"}


@router.post("/webhooks/{integration_id}")
async def inbound_webhook(integration_id: str, request: Request, db: AsyncSession = Depends(get_db)):
    body = await request.body()
    if len(body) > MAX_WEBHOOK_BYTES:
        raise HTTPException(status_code=413, detail="Payload too large")
    integ = (await db.execute(select(Integration).where(Integration.id == integration_id,
                                                        Integration.status == "active"))).scalar_one_or_none()
    secret = (integ.meta or {}).get("webhook_secret") if integ else None
    given = request.headers.get("X-Abrazy-Signature", "")
    # Same 401 for unknown integration, missing secret and bad signature: nothing to probe.
    if not secret or not hmac.compare_digest(given, sign_webhook(secret, body)):
        raise HTTPException(status_code=401, detail="Invalid webhook signature")
    try:
        payload = json.loads(body or b"{}")
    except ValueError:
        raise HTTPException(status_code=400, detail="Body must be JSON")

    task = Task(owner_id=integ.user_id, title=f"Webhook: {integ.provider}", trigger="webhook",
                description=f"Received webhook from {integ.provider}", input=payload)
    db.add(task)
    await db.commit()
    await db.refresh(task)
    try:
        import redis

        redis.from_url(settings.REDIS_URL).ping()
        worker_tasks.run_task.delay(task.id)
    except Exception:
        import threading

        threading.Thread(target=worker_tasks.run_task_local, args=(task.id,), daemon=True).start()
    return {"ok": True, "task_id": task.id}
