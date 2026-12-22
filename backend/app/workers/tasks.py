"""Celery worker: `celery -A app.workers.tasks worker --loglevel=info`

Optional. Without a worker the API runs the same jobs itself (see jobs.enqueue).
"""
from __future__ import annotations

import asyncio
import threading
import time

from celery import Celery
from celery.signals import worker_ready, worker_shutting_down

from app.core.config import settings
from app.core.redis import WORKER_KEY

celery_app = Celery("abrazy", broker=settings.CELERY_BROKER_URL, backend=settings.CELERY_RESULT_BACKEND)
celery_app.conf.update(
    task_serializer="json", result_serializer="json", accept_content=["json"],
    timezone="UTC", enable_utc=True,
    worker_prefetch_multiplier=1,  # jobs are long: do not reserve ones another worker could start
    task_ignore_result=True,
    broker_connection_retry_on_startup=True,
)

_loop: asyncio.AbstractEventLoop | None = None
_stop = threading.Event()


@celery_app.task(name="abrazy.run_job")
def run_job(kind: str, ident: str) -> None:
    # One event loop per worker process, reused for every job. asyncio.run() would make a new loop
    # each time, and the database pool stays tied to the first one ("attached to a different loop").
    global _loop
    if _loop is None:
        _loop = asyncio.new_event_loop()
        asyncio.set_event_loop(_loop)
    from app.workers import jobs

    _loop.run_until_complete(jobs.run_job(kind, ident))


@worker_ready.connect
def _start_heartbeat(**_) -> None:
    import redis

    def beat() -> None:
        while not _stop.is_set():
            try:
                redis.from_url(settings.REDIS_URL, socket_timeout=5).set(WORKER_KEY, int(time.time()), ex=60)
            except Exception:  # noqa: BLE001
                pass
            _stop.wait(20)

    threading.Thread(target=beat, daemon=True).start()


@worker_shutting_down.connect
def _stop_heartbeat(**_) -> None:
    import redis

    _stop.set()
    try:
        redis.from_url(settings.REDIS_URL, socket_timeout=2).delete(WORKER_KEY)
    except Exception:  # noqa: BLE001
        pass
