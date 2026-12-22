"""Feed API routes for dynamic agent activities, generated artifacts, and squad outputs."""
from __future__ import annotations

import logging
import re
from typing import Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import exists, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.api.deps import get_current_user
from app.core.db import get_session
from app.models import Automation, Conversation, Message, User

log = logging.getLogger("feed")
router = APIRouter(prefix="/feed", tags=["feed"])


class FeedItemOut(BaseModel):
    id: str
    type: str  # "image" | "research" | "code" | "automation" | "squad"
    title: str
    description: str
    content: str | None = None
    author: str
    author_avatar: str | None = None
    media_url: str | None = None
    timestamp: str
    conversation_id: str | None = None
    tags: list[str] = []


@router.get("", response_model=list[FeedItemOut])
async def get_feed(
    filter_type: str | None = None,
    session: AsyncSession = Depends(get_session),
    user: User = Depends(get_current_user),
) -> list[dict[str, Any]]:
    """The caller's own agent outputs, generated media and automation results.

    Security (S22): this used to be public and returned every user's private chats.
    """
    items: list[dict[str, Any]] = []

    # 1. Recent agent answers. Greetings are left out: an answer has a user message before it.
    asked = aliased(Message)
    msg_stmt = (
        select(Message, Conversation.title.label("conv_title"))
        .join(Conversation, Message.conversation_id == Conversation.id)
        .where(
            Message.sender_type == "agent", Conversation.user_id == user.id, Message.content != "",
            exists().where(asked.conversation_id == Message.conversation_id, asked.sender_type == "user",
                           asked.created_at <= Message.created_at),
        )
        .order_by(Message.created_at.desc())
        .limit(30)
    )
    result = await session.execute(msg_stmt)

    for row in result.all():
        msg = row[0]
        conv_title = row[1]

        media_url = None
        item_type = "research"
        description = msg.content[:150] + ("..." if len(msg.content) > 150 else "")

        # Check for image artifacts
        if msg.artifacts and isinstance(msg.artifacts, list):
            for art in msg.artifacts:
                if isinstance(art, dict) and art.get("type") == "image":
                    media_url = art.get("url")
                    item_type = "image"
                    break

        if not media_url:
            m = re.search(r"https://image\.pollinations\.ai/prompt/[^\s\)]+", msg.content)
            if m:
                media_url = m.group(0)
                item_type = "image"

        if "```" in msg.content:
            item_type = "code"

        title = conv_title
        if item_type == "image":
            title = f"Image: {conv_title}"

        items.append({
            "id": f"msg-{msg.id}",
            "type": item_type,
            "title": title,
            "description": description,
            "content": msg.content,
            "author": msg.sender_name or "Agent",
            "author_avatar": "🤖" if item_type != "image" else "🎨",
            "media_url": media_url,
            "timestamp": msg.created_at.isoformat(),
            "conversation_id": msg.conversation_id,
            "tags": [item_type.capitalize(), "Agent"],
        })

    # 2. Query recent automations with last_result
    auto_stmt = (
        select(Automation)
        .where(Automation.last_run_at.is_not(None), Automation.user_id == user.id)
        .order_by(Automation.last_run_at.desc())
        .limit(5)
    )
    auto_res = await session.execute(auto_stmt)
    for auto in auto_res.scalars().all():
        items.append({
            "id": f"auto-{auto.id}",
            "type": "automation",
            "title": auto.title,
            "description": auto.description or "Scheduled run",
            "content": auto.last_result,
            "author": "Automation",
            "author_avatar": "⚡",
            "media_url": None,
            "timestamp": auto.last_run_at.isoformat(),
            "conversation_id": None,
            "tags": ["Automation", auto.category.capitalize()],
        })

    items.sort(key=lambda i: i["timestamp"], reverse=True)

    # 3. Filter if requested
    if filter_type and filter_type != "all":
        items = [i for i in items if i["type"] == filter_type]

    return items
