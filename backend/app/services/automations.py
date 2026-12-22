"""Running an automation once, for the scheduler and for the Run button."""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone

from sqlalchemy import func, or_, select, update

from app.agents.llm import LLMError
from app.agents.orchestrator import run_agent
from app.agents.tools import tools_for
from app.api.access import agent_visible_to
from app.core.config import settings
from app.core.db import SessionLocal
from app.models import Agent, Automation, Conversation, Message, User

log = logging.getLogger("automations")
PAUSE_AFTER_FAILURES = 5


class AlreadyRunning(Exception):
    pass


async def run_automation(automation_id: str) -> dict | None:
    """Run and record the outcome. Returns a summary, or None if it no longer exists."""
    now = datetime.now(timezone.utc)
    async with SessionLocal() as db:
        claimed = await db.execute(
            update(Automation)
            .where(Automation.id == automation_id, or_(Automation.last_status.is_(None), Automation.last_status != "running"))
            .values(last_status="running", last_run_at=now)
        )
        await db.commit()
        auto = await db.get(Automation, automation_id)
        if auto is None:
            return None
        if claimed.rowcount == 0:
            raise AlreadyRunning
        user = await db.get(User, auto.user_id) if auto.user_id else None
        agent = None
        if user and auto.agent_id:
            agent = (await db.execute(
                select(Agent).where(Agent.id == auto.agent_id, agent_visible_to(user)))).scalar_one_or_none()

    name = agent.name if agent else "Super Agent"
    text, artifacts, error = "", [], None
    if user is None or not user.is_active:
        error = "The owner's account is not active."
    else:
        try:
            result = await asyncio.wait_for(run_agent(
                system_prompt=(agent.system_prompt if agent and agent.system_prompt
                               else "You are a capable AI assistant that carries out scheduled work for the user."),
                user_message=(
                    f"Scheduled task: {auto.title}\nNow: {now.strftime('%A %d %B %Y, %H:%M')} UTC\n\n{auto.prompt_template}\n\n"
                    "Do the task now and give the finished result. If you lack information or access you need, say exactly what is missing."
                ),
                tools=await tools_for(agent.tools if agent else None, user.id), user_id=user.id,
            ), timeout=settings.TASK_TIMEOUT_SECONDS)
            text, artifacts = result.text, result.artifacts
        except LLMError as e:
            log.warning("automation %s: %s", automation_id, e)
            error = e.user_message
        except asyncio.TimeoutError:
            error = "It took too long and was stopped."
        except Exception:
            log.exception("automation %s failed", automation_id)
            error = "Something went wrong while running this automation."

    async with SessionLocal() as db:
        auto = await db.get(Automation, automation_id)
        if auto is None:  # deleted while running
            return None
        conv_id = None
        if error is None:
            conv_id = await _deliver(db, auto, name, text, artifacts)
            auto.last_status, auto.last_error, auto.failure_count = "success", None, 0
            auto.last_result = text[:300] + ("..." if len(text) > 300 else "")
        else:
            auto.last_status, auto.last_error = "failed", error
            auto.failure_count = (auto.failure_count or 0) + 1
            if auto.failure_count >= PAUSE_AFTER_FAILURES and auto.is_active:
                auto.is_active, auto.next_run_at = False, None
                auto.last_error = f"{error} Paused after {PAUSE_AFTER_FAILURES} failures in a row."
        await db.commit()
        return {"status": auto.last_status, "error": auto.last_error, "automation_id": auto.id, "title": auto.title,
                "agent_name": name, "conversation_id": conv_id, "last_run_at": now.isoformat(), "output": text}


async def _deliver(db, auto: Automation, sender: str, text: str, artifacts: list[dict]) -> str:
    """Put the result in this automation's own chat."""
    title = f"Automation: {auto.title}"[:255]
    conv = (await db.execute(
        select(Conversation).where(Conversation.title == title, Conversation.user_id == auto.user_id).limit(1)
    )).scalar_one_or_none()
    if conv is None:
        conv = Conversation(user_id=auto.user_id, title=title, is_group=False, agent_id=auto.agent_id)
        db.add(conv)
        await db.flush()
    db.add(Message(conversation_id=conv.id, sender_type="agent", sender_id=auto.agent_id, sender_name=sender,
                   content=text, artifacts=artifacts or None))
    conv.updated_at = func.now()
    return conv.id
