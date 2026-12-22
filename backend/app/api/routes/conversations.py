"""Conversations and Messages API routes for Abrazy.ai."""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.agents.catalog import STARTERS
from app.api.access import agent_visible_to, get_own_conversation, get_visible_agent
from app.api.deps import get_current_user
from app.core.db import get_db
from app.models import Agent, Conversation, Message, User
from app.schemas import (
    ConversationCreate,
    ConversationOut,
    ConversationUpdate,
    MessageCreate,
    MessageOut,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/conversations", tags=["conversations"])


async def _enrich_conversation(conv: Conversation, db: AsyncSession) -> dict[str, Any]:
    """Helper to enrich conversation with agent avatar/name and last message."""
    agent_avatar = "🤖"
    agent_name = None

    if conv.agent:
        agent_avatar = conv.agent.avatar or "🤖"
        agent_name = conv.agent.name
    elif conv.agent_id:
        agent = (await db.execute(select(Agent).where(Agent.id == conv.agent_id))).scalar_one_or_none()
        if agent:
            agent_avatar = agent.avatar or "🤖"
            agent_name = agent.name
    elif conv.is_group:
        agent_avatar = "👥"
        agent_name = "Agent Squad"

    # Get the latest message
    latest_msg = (
        await db.execute(
            select(Message)
            .where(Message.conversation_id == conv.id)
            .order_by(Message.created_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()

    last_msg_out = MessageOut.model_validate(latest_msg) if latest_msg else None

    return {
        "id": conv.id,
        "user_id": conv.user_id,
        "title": conv.title,
        "is_group": conv.is_group,
        "agent_id": conv.agent_id,
        "member_agent_ids": conv.member_agent_ids or [],
        "created_at": conv.created_at,
        "updated_at": conv.updated_at,
        "last_message": last_msg_out,
        "agent_avatar": agent_avatar,
        "agent_name": agent_name,
    }


@router.get("", response_model=list[ConversationOut])
async def list_conversations(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    limit: int = Query(default=50, ge=1, le=100),
):
    """List the caller's conversations. A new user starts with a few official agents."""
    query = (
        select(Conversation)
        .options(selectinload(Conversation.agent))
        .where(Conversation.user_id == user.id)
        .order_by(Conversation.updated_at.desc())
        .limit(limit)
    )
    rows = (await db.execute(query)).scalars().all()

    if not rows:
        found = (await db.execute(select(Agent).where(Agent.id.in_(STARTERS)))).scalars().all()
        agents = sorted(found, key=lambda a: STARTERS.index(a.id))
        now = datetime.now(timezone.utc)
        for n, agent in enumerate(agents):  # the list is newest first, so keep the catalog's order
            conv = Conversation(user_id=user.id, title=agent.name, is_group=False, agent_id=agent.id,
                                updated_at=now - timedelta(seconds=n))
            db.add(conv)
            await db.flush()
            db.add(Message(
                conversation_id=conv.id,
                sender_type="agent",
                sender_id=agent.id,
                sender_name=agent.name,
                content=f"Hi, I'm {agent.name}. {agent.description}",
            ))
        if agents:
            await db.commit()
            rows = (await db.execute(query)).scalars().all()

    return [await _enrich_conversation(c, db) for c in rows]


@router.post("", response_model=ConversationOut, status_code=status.HTTP_201_CREATED)
async def create_conversation(
    body: ConversationCreate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Create a new 1-on-1 or multi-agent group conversation owned by the caller."""
    title = body.title
    agent = None
    if body.agent_id:
        agent = await get_visible_agent(db, body.agent_id, user)
        if not body.is_group and (title == "New Chat" or not title):
            title = agent.name

    member_ids: list[str] = []
    if body.member_agent_ids:
        visible = (
            await db.execute(
                select(Agent.id).where(Agent.id.in_(body.member_agent_ids), agent_visible_to(user))
            )
        ).scalars().all()
        allowed = set(visible)
        member_ids = [a for a in body.member_agent_ids if a in allowed]
    if body.is_group and not member_ids:
        raise HTTPException(status_code=422, detail="Choose at least one agent for the group.")

    conv = Conversation(
        user_id=user.id,
        title=title,
        is_group=body.is_group,
        agent_id=body.agent_id,
        member_agent_ids=member_ids,
    )
    db.add(conv)
    await db.flush()

    if body.is_group:
        db.add(Message(
            conversation_id=conv.id,
            sender_type="system",
            sender_id="system",
            sender_name="System",
            content=f"Group '{title}' created with {len(member_ids)} agents ready to collaborate!",
        ))
    elif agent:
        db.add(Message(
            conversation_id=conv.id,
            sender_type="agent",
            sender_id=agent.id,
            sender_name=agent.name,
            content=f"Hi, I'm {agent.name}. {agent.description}",
        ))

    await db.commit()
    await db.refresh(conv)
    return await _enrich_conversation(conv, db)


@router.get("/{conversation_id}", response_model=ConversationOut)
async def get_conversation(
    conversation_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    conv = await get_own_conversation(db, conversation_id, user)
    return await _enrich_conversation(conv, db)


@router.patch("/{conversation_id}", response_model=ConversationOut)
async def update_conversation(
    conversation_id: str,
    body: ConversationUpdate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    conv = await get_own_conversation(db, conversation_id, user)
    if body.title is not None:
        conv.title = body.title
    if body.member_agent_ids is not None:
        visible = (
            await db.execute(
                select(Agent.id).where(Agent.id.in_(body.member_agent_ids), agent_visible_to(user))
            )
        ).scalars().all()
        allowed = set(visible)
        conv.member_agent_ids = [a for a in body.member_agent_ids if a in allowed]
    await db.commit()
    await db.refresh(conv)
    return await _enrich_conversation(conv, db)


@router.delete("/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_conversation(
    conversation_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    conv = await get_own_conversation(db, conversation_id, user)
    await db.delete(conv)
    await db.commit()
    return None


@router.get("/{conversation_id}/messages", response_model=list[MessageOut])
async def list_messages(
    conversation_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    limit: int = Query(default=100, ge=1, le=500),
):
    """Most recent `limit` messages, returned oldest-first for display."""
    await get_own_conversation(db, conversation_id, user)
    newest = (
        await db.execute(
            select(Message)
            .where(Message.conversation_id == conversation_id)
            .order_by(Message.created_at.desc())
            .limit(limit)
        )
    ).scalars().all()
    return list(reversed(newest))


@router.post("/{conversation_id}/messages", response_model=MessageOut, status_code=status.HTTP_201_CREATED)
async def create_message(
    conversation_id: str,
    body: MessageCreate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Add a user message. Sender is always the caller: clients cannot post as an agent."""
    conv = await get_own_conversation(db, conversation_id, user)
    msg = Message(
        conversation_id=conversation_id,
        sender_type="user",
        sender_id=user.id,
        sender_name=user.full_name or "You",
        content=body.content,
        artifacts=body.artifacts,
    )
    db.add(msg)
    conv.updated_at = func.now()
    await db.commit()
    await db.refresh(msg)
    return msg
