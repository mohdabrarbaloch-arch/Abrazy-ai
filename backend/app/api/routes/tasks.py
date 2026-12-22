"""Task routes (create, list, get, cancel) and the streaming chat endpoint."""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.access import get_owned, get_visible_agent
from app.api.deps import get_current_user
from app.core.db import get_db
from app.models import Task, User
from app.realtime.hub import hub
from app.schemas import TaskCreate, TaskOut
from app.services import chat
from app.workers.jobs import enqueue

router = APIRouter(prefix="/tasks", tags=["tasks"])

MAX_MESSAGE_CHARS = 20_000
ALLOWED_PROVIDERS = {"groq", "gemini", "openai", "anthropic", "ollama"}


@router.get("", response_model=list[TaskOut])
async def list_tasks(
    user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db), limit: int = Query(default=100, ge=1, le=500)
):
    return (await db.execute(
        select(Task).where(Task.owner_id == user.id).order_by(Task.created_at.desc()).limit(limit)
    )).scalars().all()


@router.post("", response_model=TaskOut, status_code=201)
async def create_task(body: TaskCreate, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    if body.agent_id:
        await get_visible_agent(db, body.agent_id, user)
    task = Task(owner_id=user.id, trigger="manual", **body.model_dump())
    db.add(task)
    await db.commit()
    await db.refresh(task)
    await enqueue("task", task.id)
    return task


@router.get("/{task_id}", response_model=TaskOut)
async def get_task(task_id: str, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return await get_owned(db, Task, task_id, Task.owner_id, user, "Task")


@router.post("/{task_id}/cancel", response_model=TaskOut)
async def cancel_task(task_id: str, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """Stop a waiting or running task. The worker notices within a few seconds."""
    task = await get_owned(db, Task, task_id, Task.owner_id, user, "Task")
    res = await db.execute(
        update(Task).where(Task.id == task_id, Task.status.in_(("pending", "running")))
        .values(status="cancelled", error="Cancelled by user", finished_at=datetime.now(timezone.utc))
        .execution_options(synchronize_session=False)
    )
    await db.commit()
    if res.rowcount == 0:
        raise HTTPException(status_code=409, detail="This task has already finished.")
    await db.refresh(task)
    hub.broadcast(task_id, {"type": "status", "state": "cancelled"})
    hub.broadcast(task_id, {"type": "done", "state": "cancelled"})
    return task


class ChatIn(BaseModel):
    message: str
    conversation_id: str | None = Field(default=None, max_length=64)
    agent_id: str | None = Field(default=None, max_length=64)
    agent_name: str | None = Field(default=None, max_length=255)
    provider: str | None = Field(default=None, max_length=32)
    model: str | None = Field(default=None, max_length=100)
    api_key: str | None = Field(default=None, max_length=512)


@router.post("/chat/stream")
async def chat_stream(body: ChatIn, user: User = Depends(get_current_user)):
    if not body.message.strip():
        raise HTTPException(status_code=422, detail="Message cannot be empty")
    if len(body.message) > MAX_MESSAGE_CHARS:
        raise HTTPException(status_code=413, detail=f"Message is longer than {MAX_MESSAGE_CHARS} characters")
    provider = (body.provider or "").lower() or None
    if provider and provider not in ALLOWED_PROVIDERS:
        raise HTTPException(status_code=422, detail=f"Unknown provider. Use one of: {', '.join(sorted(ALLOWED_PROVIDERS))}")
    turn = await chat.prepare(
        user, message=body.message, conversation_id=body.conversation_id, agent_id=body.agent_id,
        agent_name=body.agent_name or "", provider=provider, model=body.model, api_key=body.api_key or None,
    )
    return StreamingResponse(chat.stream(turn), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
