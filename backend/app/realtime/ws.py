"""WebSocket endpoint for live task status updates.

Client connects to /ws/tasks/{task_id} and receives streamed events:
  {"type":"status","state":"running"} | {"type":"delta","delta":"..."} |
  {"type":"tool_start","tool":"web_search"} | {"type":"tool_done",...} | {"type":"ping"} |
  {"type":"done","state":"success|failed|cancelled","message":"...","error":"..."}
"""
from __future__ import annotations

import asyncio
import json
import logging

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.core.security import decode_token
from app.realtime.hub import hub

router = APIRouter()
log = logging.getLogger("ws")
POLL_SECONDS = 5
FINAL = ("success", "failed", "cancelled")


async def _task_state(task_id: str) -> tuple[str, str | None, str | None]:
    from app.core.db import SessionLocal
    from app.models import Task

    async with SessionLocal() as db:
        t = await db.get(Task, task_id)
        return (t.status, (t.output or {}).get("result"), t.error) if t else ("failed", None, "Task not found")


async def _owns_task(user_id: str | None, task_id: str, version: int = 0) -> bool:
    if not user_id:
        return False
    from sqlalchemy import select

    from app.core.db import SessionLocal
    from app.models import Task, User

    async with SessionLocal() as db:
        user = await db.get(User, user_id)
        if user is None or not user.is_active or version != user.token_version:
            return False
        row = (await db.execute(select(Task.id).where(Task.id == task_id, Task.owner_id == user_id))).first()
        return row is not None


@router.websocket("/ws/tasks/{task_id}")
async def task_ws(ws: WebSocket, task_id: str):
    # Token delivered as ?token=... (WS cannot set Authorization header easily)
    token = ws.query_params.get("token")
    try:
        payload = decode_token(token or "")
    except Exception:
        await ws.close(code=4401)
        return
    # Audit S15: only access tokens, and only the task's owner may listen.
    if payload.get("type") != "access" or not await _owns_task(payload.get("sub"), task_id, payload.get("ver", 0)):
        await ws.close(code=4403)
        return
    await ws.accept()

    queue: asyncio.Queue = asyncio.Queue(maxsize=5000)

    def _on_event(ev: dict) -> None:
        if not queue.full():
            queue.put_nowait(ev)

    async def _relay() -> None:
        try:
            async for ev in hub.remote_events(task_id):
                _on_event(ev)
        except Exception as e:  # noqa: BLE001
            log.info("live relay stopped, polling instead: %s", type(e).__name__)

    # Subscribe before reading the current state, so nothing falls in between
    hub.subscribe(task_id, _on_event)
    relay = asyncio.create_task(_relay())
    last_state = None
    try:
        while True:
            try:
                ev = await asyncio.wait_for(queue.get(), timeout=POLL_SECONDS if last_state else 0.01)
            except asyncio.TimeoutError:
                # Also the safety net when an event was missed, and how a closed tab is noticed
                state, result, error = await _task_state(task_id)
                if state != last_state:
                    last_state = state
                    await ws.send_text(json.dumps({"type": "status", "state": state}))
                else:
                    await ws.send_text(json.dumps({"type": "ping"}))
                if state in FINAL:
                    if queue.empty():
                        await ws.send_text(json.dumps({"type": "done", "state": state, "message": result, "error": error}))
                        break
                continue
            if ev.get("type") == "status":
                last_state = ev.get("state")
            await ws.send_text(json.dumps(ev, default=str))
            if ev.get("type") == "done":
                break
        await ws.close()
    except (WebSocketDisconnect, RuntimeError):
        pass  # the browser went away
    finally:
        relay.cancel()
        hub.unsubscribe(task_id, _on_event)
