"""Starts due automations and cleans up after crashes. Runs inside each API process.

Safe with several instances: a due run is claimed by moving `next_run_at` forward with a
conditional UPDATE, so exactly one instance gets it. New, edited and paused automations are
picked up on the next tick without a restart.
"""
from __future__ import annotations

import asyncio
import logging
import time
from datetime import datetime, timedelta, timezone

from sqlalchemy import or_, select, update

from app.core.config import settings
from app.core.db import SessionLocal
from app.models import Automation, Task
from app.services.schedule import ScheduleError, next_run, to_cron
from app.workers.jobs import enqueue

log = logging.getLogger("scheduler")
TICK_SECONDS = 30
_requeued: dict[str, float] = {}


async def tick(now: datetime | None = None) -> list[str]:
    """One pass. Returns the ids of automations started by this instance."""
    now = now or datetime.now(timezone.utc)
    await _plan_unplanned(now)
    started = []
    async with SessionLocal() as db:
        due = (await db.execute(
            select(Automation).where(Automation.is_active.is_(True), Automation.next_run_at <= now)
            .order_by(Automation.next_run_at).limit(100)
        )).scalars().all()
        for a in due:
            # From now, not from the missed time: after downtime it runs once, not once per missed slot
            following = next_run(a.schedule_cron, a.timezone, now)
            res = await db.execute(
                update(Automation).where(Automation.id == a.id, Automation.next_run_at == a.next_run_at, Automation.is_active.is_(True))
                .values(next_run_at=following).execution_options(synchronize_session=False)
            )
            await db.commit()
            if res.rowcount == 1:
                started.append(a.id)
    for ident in started:
        await enqueue("automation", ident)
    await _recover(now)
    return started


async def _plan_unplanned(now: datetime) -> None:
    """Active automations with no next run: saved by an older version, or just switched on."""
    async with SessionLocal() as db:
        rows = (await db.execute(
            select(Automation).where(Automation.is_active.is_(True), Automation.next_run_at.is_(None), Automation.schedule_cron != "")
            .limit(200)
        )).scalars().all()
        for a in rows:
            try:
                a.schedule_cron = to_cron(a.schedule_cron)
                a.next_run_at = next_run(a.schedule_cron, a.timezone, now)
                if a.schedule_cron and a.next_run_at is None:
                    raise ScheduleError("That schedule never runs again.")
            except ScheduleError as e:
                a.is_active, a.last_status, a.last_error = False, "failed", str(e)
        await db.commit()


async def _recover(now: datetime) -> None:
    """Work left behind by a crash or restart must not look 'running' forever."""
    stale = now - timedelta(seconds=settings.TASK_TIMEOUT_SECONDS + 120)
    async with SessionLocal() as db:
        await db.execute(
            update(Task).where(Task.status == "running", or_(Task.started_at.is_(None), Task.started_at < stale))
            .values(status="failed", error="The server restarted while this task was running.", finished_at=now)
        )
        await db.execute(
            update(Automation).where(Automation.last_status == "running", Automation.last_run_at < stale)
            .values(last_status="failed", last_error="The server restarted during this run.")
        )
        await db.commit()
        waiting = (await db.execute(
            select(Task.id).where(Task.status == "pending", Task.created_at < now - timedelta(minutes=2),
                                  Task.created_at > now - timedelta(days=1)).limit(20)
        )).scalars().all()
    clock = time.monotonic()
    for k in [k for k, t in _requeued.items() if clock - t > 600]:
        del _requeued[k]
    for ident in waiting:
        if ident not in _requeued:
            _requeued[ident] = clock
            await enqueue("task", ident)


async def run_forever() -> None:
    while True:
        try:
            await tick()
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("scheduler tick failed")
        await asyncio.sleep(TICK_SECONDS)
