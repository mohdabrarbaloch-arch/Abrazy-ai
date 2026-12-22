"""Approval queue: agents propose outside actions, the user approves, then they run once."""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import select, update

from app.core.db import SessionLocal
from app.models import PendingAction
from app.services.integrations import IntegrationError

log = logging.getLogger("actions")
EXPIRES_AFTER = timedelta(hours=24)


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def view(a: PendingAction) -> dict:
    status = a.status
    if status == "pending" and _aware(a.created_at) < datetime.now(timezone.utc) - EXPIRES_AFTER:
        status = "expired"
    return {"id": a.id, "tool": a.tool, "args": a.args, "summary": a.summary, "status": status, "result": a.result,
            "created_at": _aware(a.created_at).isoformat()}


async def propose(user_id: str, tool: str, args: dict, summary: str) -> PendingAction:
    async with SessionLocal() as db:
        a = PendingAction(user_id=user_id, tool=tool, args=args, summary=summary)
        db.add(a)
        await db.commit()
        await db.refresh(a)
        return a


async def _get(db, user_id: str, action_id: str) -> PendingAction | None:
    return (await db.execute(
        select(PendingAction).where(PendingAction.id == action_id, PendingAction.user_id == user_id)
    )).scalar_one_or_none()


async def _claim(db, a: PendingAction, new_status: str) -> bool:
    """Move pending -> new_status exactly once, even if two clicks arrive together."""
    res = await db.execute(
        update(PendingAction).where(PendingAction.id == a.id, PendingAction.status == "pending")
        .values(status=new_status, resolved_at=datetime.now(timezone.utc)).execution_options(synchronize_session=False)
    )
    await db.commit()
    await db.refresh(a)
    return res.rowcount == 1


async def reject(user_id: str, action_id: str) -> dict | None:
    async with SessionLocal() as db:
        a = await _get(db, user_id, action_id)
        if a is None:
            return None
        await _claim(db, a, "rejected")
        return view(a)


async def approve(user_id: str, action_id: str) -> dict | None:
    from app.agents.tools import OutboundTool, get_tool

    async with SessionLocal() as db:
        a = await _get(db, user_id, action_id)
        if a is None:
            return None
        if view(a)["status"] == "expired":
            await _claim(db, a, "expired")
            return view(a)
        if not await _claim(db, a, "running"):
            return view(a)  # already handled: report what happened, do not send twice
        tool_name, args = a.tool, dict(a.args)

    tool = get_tool(tool_name)
    try:
        if not isinstance(tool, OutboundTool):
            raise IntegrationError("This action is no longer available.")
        status, result = "done", await tool.execute(user_id, args)
    except IntegrationError as e:
        status, result = "failed", {"error": str(e)}
    except Exception:
        log.exception("action %s failed", action_id)
        status, result = "failed", {"error": "Something went wrong while running this action."}

    async with SessionLocal() as db:
        a = await _get(db, user_id, action_id)
        a.status, a.result = status, result
        await db.commit()
        await db.refresh(a)
        return view(a)
