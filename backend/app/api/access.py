"""Shared authorization helpers.

Every query for user-owned data goes through these so that ownership is checked in
one place. A missing object and an object owned by someone else both return 404, so
callers cannot probe which IDs exist.
"""
from __future__ import annotations

from typing import Any, TypeVar

from fastapi import HTTPException
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Agent, Conversation, User

T = TypeVar("T")


def not_found(what: str) -> HTTPException:
    return HTTPException(status_code=404, detail=f"{what} not found")


def agent_visible_to(user: User | None):
    """SQL condition: agents this user may see or chat with."""
    public = or_(Agent.is_official.is_(True), Agent.is_public.is_(True))
    if user is None:
        return public
    return or_(public, Agent.owner_id == user.id)


async def get_owned(db: AsyncSession, model: type[T], obj_id: str, owner_col: Any, user: User, what: str) -> T:
    """Load a row by id that belongs to `user`, or raise 404."""
    row = (
        await db.execute(select(model).where(model.id == obj_id, owner_col == user.id))  # type: ignore[attr-defined]
    ).scalar_one_or_none()
    if row is None:
        raise not_found(what)
    return row


async def get_visible_agent(db: AsyncSession, agent_id: str, user: User | None) -> Agent:
    agent = (
        await db.execute(select(Agent).where(Agent.id == agent_id, agent_visible_to(user)))
    ).scalar_one_or_none()
    if agent is None:
        raise not_found("Agent")
    return agent


async def get_own_conversation(db: AsyncSession, conversation_id: str, user: User) -> Conversation:
    return await get_owned(db, Conversation, conversation_id, Conversation.user_id, user, "Conversation")
