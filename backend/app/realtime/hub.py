"""Live task events for WebSockets.

`broadcast` delivers to listeners in this process at once and, when Redis is available, also
publishes the event so listeners on other API instances (or an API whose task runs in a Celery
worker) receive it. Events carry their origin so nobody handles their own event twice.
"""
from __future__ import annotations

import asyncio
import json
import logging
import uuid
from collections.abc import AsyncIterator, Callable

from app.core.redis import drop_redis, get_redis

log = logging.getLogger("hub")
ORIGIN = uuid.uuid4().hex


def _channel(task_id: str) -> str:
    return f"abrazy:task:{task_id}"


class _Hub:
    def __init__(self) -> None:
        self._subs: dict[str, set[Callable[[dict], None]]] = {}
        self._queue: asyncio.Queue | None = None
        self._sender: asyncio.Task | None = None

    def subscribe(self, task_id: str, cb: Callable[[dict], None]) -> None:
        self._subs.setdefault(task_id, set()).add(cb)

    def unsubscribe(self, task_id: str, cb: Callable[[dict], None]) -> None:
        subs = self._subs.get(task_id)
        if subs:
            subs.discard(cb)
            if not subs:
                self._subs.pop(task_id, None)

    def broadcast(self, task_id: str, event: dict) -> None:
        """Call from the event loop. Order is kept."""
        for cb in list(self._subs.get(task_id, ())):
            try:
                cb(event)
            except Exception:  # noqa: BLE001
                log.exception("listener failed")
        loop = asyncio.get_running_loop()
        if self._sender is None or self._sender.done() or self._sender.get_loop() is not loop:
            self._queue = asyncio.Queue()
            self._sender = loop.create_task(self._send_loop(self._queue))
        self._queue.put_nowait((task_id, event))

    async def _send_loop(self, queue: asyncio.Queue) -> None:
        while True:
            task_id, event = await queue.get()
            try:
                r = await get_redis()
                if r is not None:
                    await r.publish(_channel(task_id), json.dumps({"o": ORIGIN, "e": event}, default=str))
            except Exception:  # noqa: BLE001
                await drop_redis()
            finally:
                queue.task_done()

    async def flush(self) -> None:
        """Wait until everything is published. A worker's loop stops when its job ends."""
        if self._queue is not None and self._sender is not None and not self._sender.done():
            try:
                await asyncio.wait_for(self._queue.join(), timeout=5)
            except asyncio.TimeoutError:
                pass

    async def remote_events(self, task_id: str) -> AsyncIterator[dict]:
        """Events published by other processes. Ends at once when there is no Redis."""
        r = await get_redis()
        if r is None:
            return
        pubsub = r.pubsub()
        try:
            await pubsub.subscribe(_channel(task_id))
            while True:
                m = await pubsub.get_message(ignore_subscribe_messages=True, timeout=1.0)
                if m and m.get("type") == "message":
                    data = json.loads(m["data"])
                    if data.get("o") != ORIGIN:
                        yield data["e"]
        finally:
            await pubsub.aclose()


hub = _Hub()
