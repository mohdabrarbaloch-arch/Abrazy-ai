"""Automations: work an agent does on a schedule."""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.access import get_visible_agent
from app.api.deps import get_current_user
from app.core.config import settings
from app.core.db import get_session
from app.models import Agent, Automation, User
from app.services.automations import AlreadyRunning, run_automation
from app.services.schedule import ScheduleError, check_interval, next_run, to_cron, zone

router = APIRouter(prefix="/automations", tags=["automations"])
_manual_runs: set[asyncio.Task] = set()


class AutomationCreate(BaseModel):
    title: str = Field(..., min_length=2, max_length=255)
    description: str = Field("", max_length=1000)
    agent_id: str | None = None
    schedule_cron: str = Field("0 9 * * *", max_length=64)  # cron, or text such as "Daily at 09:00"
    timezone: str = Field("UTC", max_length=64)
    prompt_template: str = Field(..., min_length=1, max_length=20_000)
    category: str = Field("work", max_length=64)
    is_active: bool = True


class AutomationUpdate(BaseModel):
    title: str | None = Field(None, min_length=2, max_length=255)
    description: str | None = Field(None, max_length=1000)
    schedule_cron: str | None = Field(None, max_length=64)
    timezone: str | None = Field(None, max_length=64)
    prompt_template: str | None = Field(None, min_length=1, max_length=20_000)


class AutomationOut(BaseModel):
    id: str
    user_id: str | None = None
    title: str
    description: str
    agent_id: str | None = None
    agent_name: str | None = None
    schedule_cron: str
    timezone: str
    next_run_at: datetime | None = None
    prompt_template: str
    category: str
    is_active: bool
    last_run_at: datetime | None = None
    last_status: str | None = None
    last_error: str | None = None
    last_result: str | None = None
    created_at: datetime


def _utc(dt: datetime | None) -> datetime | None:
    return dt.replace(tzinfo=timezone.utc) if dt and dt.tzinfo is None else dt


def _out(a: Automation, agent_name: str | None) -> dict[str, Any]:
    return {
        **{k: getattr(a, k) for k in ("id", "user_id", "title", "description", "agent_id", "schedule_cron", "timezone",
                                      "prompt_template", "category", "is_active", "last_status", "last_error", "last_result")},
        "agent_name": agent_name or "Super Agent",
        "next_run_at": _utc(a.next_run_at) if a.is_active else None,
        "last_run_at": _utc(a.last_run_at), "created_at": _utc(a.created_at),
    }


async def _own(session: AsyncSession, automation_id: str, user: User) -> tuple[Automation, str | None]:
    row = (await session.execute(
        select(Automation, Agent.name).outerjoin(Agent, Automation.agent_id == Agent.id)
        .where(Automation.id == automation_id, Automation.user_id == user.id)
    )).first()
    if row is None:
        raise HTTPException(status_code=404, detail="Automation not found")
    return row[0], row[1]


def _plan(a: Automation, schedule: str, tz: str) -> None:
    """Validate the schedule and set the next run."""
    try:
        zone(tz)
        cron = to_cron(schedule)
        check_interval(cron, tz, settings.MIN_AUTOMATION_INTERVAL_MINUTES)
    except ScheduleError as e:
        raise HTTPException(status_code=422, detail=str(e))
    a.schedule_cron, a.timezone = cron, tz
    a.next_run_at = next_run(cron, tz, datetime.now(timezone.utc)) if a.is_active else None


@router.get("", response_model=list[AutomationOut])
async def list_automations(
    category: str | None = None, session: AsyncSession = Depends(get_session), user: User = Depends(get_current_user)
):
    stmt = (select(Automation, Agent.name).outerjoin(Agent, Automation.agent_id == Agent.id)
            .where(Automation.user_id == user.id))
    if category:
        stmt = stmt.where(Automation.category == category)
    return [_out(a, name) for a, name in (await session.execute(stmt.order_by(Automation.created_at.desc()))).all()]


@router.post("", response_model=AutomationOut, status_code=201)
async def create_automation(
    payload: AutomationCreate, session: AsyncSession = Depends(get_session), user: User = Depends(get_current_user)
):
    count = (await session.execute(select(func.count(Automation.id)).where(Automation.user_id == user.id))).scalar() or 0
    if count >= settings.MAX_AUTOMATIONS_PER_USER:
        raise HTTPException(status_code=409, detail=f"You can have up to {settings.MAX_AUTOMATIONS_PER_USER} automations. Delete one first.")
    agent = await get_visible_agent(session, payload.agent_id, user) if payload.agent_id else None
    auto = Automation(user_id=user.id, **payload.model_dump(exclude={"schedule_cron", "timezone"}))
    _plan(auto, payload.schedule_cron, payload.timezone)
    session.add(auto)
    await session.commit()
    await session.refresh(auto)
    return _out(auto, agent.name if agent else None)


@router.patch("/{automation_id}", response_model=AutomationOut)
async def update_automation(
    automation_id: str, payload: AutomationUpdate,
    session: AsyncSession = Depends(get_session), user: User = Depends(get_current_user),
):
    auto, name = await _own(session, automation_id, user)
    data = payload.model_dump(exclude_none=True)
    for k in ("title", "description", "prompt_template"):
        if k in data:
            setattr(auto, k, data[k])
    if "schedule_cron" in data or "timezone" in data:
        _plan(auto, data.get("schedule_cron", auto.schedule_cron), data.get("timezone", auto.timezone))
    await session.commit()
    await session.refresh(auto)
    return _out(auto, name)


@router.patch("/{automation_id}/toggle", response_model=AutomationOut)
async def toggle_automation(
    automation_id: str, session: AsyncSession = Depends(get_session), user: User = Depends(get_current_user)
):
    auto, name = await _own(session, automation_id, user)
    auto.is_active = not auto.is_active
    auto.failure_count = 0
    _plan(auto, auto.schedule_cron, auto.timezone)
    await session.commit()
    await session.refresh(auto)
    return _out(auto, name)


@router.post("/{automation_id}/run")
async def run_automation_now(
    automation_id: str, session: AsyncSession = Depends(get_session), user: User = Depends(get_current_user)
):
    """Run now and return the result. A failure is reported as a failure (502), with the reason."""
    await _own(session, automation_id, user)
    await session.commit()  # give the connection back while the agent works
    job = asyncio.create_task(run_automation(automation_id))
    _manual_runs.add(job)
    job.add_done_callback(_manual_runs.discard)
    try:
        result = await asyncio.shield(job)  # keeps going if the browser disconnects
    except AlreadyRunning:
        raise HTTPException(status_code=409, detail="This automation is already running.")
    if result is None:
        raise HTTPException(status_code=404, detail="Automation not found")
    if result["status"] != "success":
        raise HTTPException(status_code=502, detail=result["error"])
    return result


@router.delete("/{automation_id}", status_code=204, response_model=None)
async def delete_automation(
    automation_id: str, session: AsyncSession = Depends(get_session), user: User = Depends(get_current_user)
) -> None:
    auto, _ = await _own(session, automation_id, user)
    await session.delete(auto)
    await session.commit()
