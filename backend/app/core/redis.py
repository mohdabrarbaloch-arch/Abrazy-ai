"""Shared async Redis access that never blocks or breaks the app when Redis is missing."""
from __future__ import annotations

import logging
import time

from app.core.config import settings

log = logging.getLogger("redis")

_client = None
_retry_at = 0.0
WORKER_KEY = "abrazy:worker:alive"


async def get_redis():
    """A connected client, or None. A failed connection is retried at most every 30 seconds."""
    global _client, _retry_at
    if settings.ENVIRONMENT == "test" or not settings.REDIS_URL:
        return None
    if _client is None and time.monotonic() >= _retry_at:
        _retry_at = time.monotonic() + 30
        try:
            import redis.asyncio as aioredis

            c = aioredis.from_url(settings.REDIS_URL, socket_connect_timeout=1, socket_timeout=5, health_check_interval=30)
            await c.ping()
            _client = c
        except Exception as e:  # noqa: BLE001
            log.info("Redis is not available, using in-process fallbacks: %s", type(e).__name__)
    return _client


async def drop_redis() -> None:
    """Forget a broken connection so the next call reconnects."""
    global _client
    c, _client = _client, None
    if c is not None:
        try:
            await c.aclose()
        except Exception:  # noqa: BLE001
            pass


async def worker_is_alive() -> bool:
    """True while a Celery worker is refreshing its heartbeat. Redis alone is not enough: jobs
    queued with no worker running would wait forever."""
    r = await get_redis()
    if r is None:
        return False
    try:
        return bool(await r.exists(WORKER_KEY))
    except Exception:  # noqa: BLE001
        await drop_redis()
        return False
