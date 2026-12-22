"""Approve or reject actions proposed by agents."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.db import get_db
from app.models import PendingAction, User
from app.services import actions

router = APIRouter(prefix="/actions", tags=["actions"])


@router.get("")
async def list_actions(
    ids: str | None = Query(default=None, max_length=4000),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    q = select(PendingAction).where(PendingAction.user_id == user.id)
    if ids:
        q = q.where(PendingAction.id.in_(ids.split(",")[:100]))
    rows = (await db.execute(q.order_by(PendingAction.created_at.desc()).limit(100))).scalars().all()
    return [actions.view(a) for a in rows]


@router.post("/{action_id}/approve")
async def approve(action_id: str, user: User = Depends(get_current_user)):
    out = await actions.approve(user.id, action_id)
    if out is None:
        raise HTTPException(status_code=404, detail="Action not found")
    return out


@router.post("/{action_id}/reject")
async def reject(action_id: str, user: User = Depends(get_current_user)):
    out = await actions.reject(user.id, action_id)
    if out is None:
        raise HTTPException(status_code=404, detail="Action not found")
    return out
