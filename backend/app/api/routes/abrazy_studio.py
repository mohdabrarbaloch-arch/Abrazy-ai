"""Improve a message before it is sent to an agent."""
from __future__ import annotations

import asyncio
import logging

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.agents.llm import LLMError, Message
from app.agents.orchestrator import candidates, run_with_fallback
from app.api.deps import get_current_user
from app.models import User

log = logging.getLogger("improve")
router = APIRouter(prefix="/enhance-prompt", tags=["improve"])

RULES = (
    "Rewrite the user's message so an AI assistant understands it better. Keep their meaning, language and script. "
    "Make the goal, the needed details and the wished format clear. Put unknown details in [brackets] instead of "
    "inventing them. Do not answer the message. Return only the rewritten message."
)


class ImproveIn(BaseModel):
    prompt: str = Field(..., min_length=1, max_length=8000)


class ImproveOut(BaseModel):
    original_prompt: str
    enhanced_prompt: str


@router.post("", response_model=ImproveOut)
async def improve(body: ImproveIn, user: User = Depends(get_current_user)):
    text = ""
    try:
        async with asyncio.timeout(40):
            async for ev in run_with_fallback(
                candidates(), [Message(role="system", content=RULES), Message(role="user", content=body.prompt)], [], user.id
            ):
                text += ev.get("delta", "")
    except (LLMError, TimeoutError) as e:
        log.warning("improve failed: %s", e)
    if not text.strip():
        raise HTTPException(status_code=503, detail="Could not improve the message right now. Your text is unchanged.")
    return ImproveOut(original_prompt=body.prompt, enhanced_prompt=text.strip())
