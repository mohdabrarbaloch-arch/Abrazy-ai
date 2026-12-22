"""One chat turn: load context, let one agent or a group answer, stream events, save replies."""
from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import AsyncIterator
from dataclasses import dataclass, field

from fastapi import HTTPException
from sqlalchemy import func, select, update

from app.agents.llm import LLMError, Message
from app.agents.orchestrator import candidates, run_with_fallback
from app.agents.tools import DEFAULT_TOOLS, tools_for
from app.api.access import agent_visible_to
from app.core.db import SessionLocal
from app.models import Agent, Conversation, User
from app.models import Message as DBMessage
from app.services import memory

log = logging.getLogger("chat")

HISTORY_MESSAGES = 20
HISTORY_CHARS = 24_000
_background: set[asyncio.Task] = set()


def _spawn(coro) -> None:
    """Run detached from the request, so it finishes even if the user closes the tab."""
    t = asyncio.create_task(coro)
    _background.add(t)
    t.add_done_callback(_background.discard)


@dataclass
class Speaker:
    id: str | None
    name: str
    avatar: str
    system: str
    tools: list[str]


@dataclass
class Turn:
    user_id: str
    conversation_id: str
    is_new: bool
    is_group: bool
    message: str
    history: list[Message]
    speakers: list[Speaker]
    provider: str | None = None
    model: str | None = None
    api_key: str | None = None
    notes: list[str] = field(default_factory=list)


async def _speaker(agent: Agent | None, fallback_name: str, user_id: str) -> Speaker:
    if agent is None:
        name = fallback_name or "AI Assistant"
        return Speaker(None, name, "🤖", f"You are {name}, a helpful AI assistant in Abrazy AI. Be clear, accurate and concise.",
                       await tools_for(list(DEFAULT_TOOLS), user_id))
    system = agent.system_prompt or (
        f"You are {agent.name}, an AI agent for {agent.category}. {agent.description or ''} Be clear, accurate and concise."
    )
    return Speaker(agent.id, agent.name, agent.avatar or "🤖", system, await tools_for(agent.tools, user_id))


async def _history(db, conv: Conversation) -> list[Message]:
    rows = (await db.execute(
        select(DBMessage).where(DBMessage.conversation_id == conv.id, DBMessage.sender_type != "system")
        .order_by(DBMessage.created_at.desc()).limit(HISTORY_MESSAGES)
    )).scalars().all()
    out: list[Message] = []
    budget = HISTORY_CHARS
    for r in rows:  # newest first, so the oldest messages are the ones dropped
        text = (r.content or "")[:4000]
        if not text:
            continue
        budget -= len(text)
        if budget < 0:
            break
        if r.sender_type == "user":
            out.append(Message(role="user", content=text))
        else:
            out.append(Message(role="assistant", content=f"[{r.sender_name}]: {text}" if conv.is_group else text))
    out.reverse()
    while out and out[0].role == "assistant":  # providers expect the user to speak first
        out.pop(0)
    return out


async def prepare(
    user: User, *, message: str, conversation_id: str | None, agent_id: str | None, agent_name: str,
    provider: str | None, model: str | None, api_key: str | None,
) -> Turn:
    async with SessionLocal() as db:
        conv = await db.get(Conversation, conversation_id) if conversation_id else None
        if conv is not None and conv.user_id != user.id:
            raise HTTPException(status_code=404, detail="Conversation not found")

        async def visible(cond) -> Agent | None:
            return (await db.execute(
                select(Agent).where(cond, agent_visible_to(user)).order_by(Agent.is_official.desc()).limit(1)
            )).scalar_one_or_none()

        agents: list[Agent] = []
        if conv is not None and conv.is_group:
            ids = conv.member_agent_ids or []
            found = {a.id: a for a in (await db.execute(
                select(Agent).where(Agent.id.in_(ids), agent_visible_to(user)))).scalars().all()}
            agents = [found[i] for i in ids if i in found]
        else:
            # The conversation's own agent, then the requested one, then an exact name match
            for cond in (
                Agent.id == conv.agent_id if conv and conv.agent_id else None,
                Agent.id == agent_id if agent_id else None,
                func.lower(Agent.name) == agent_name.strip().lower() if agent_name.strip() else None,
            ):
                agent = await visible(cond) if cond is not None else None
                if agent:
                    agents = [agent]
                    break

        # Read history before saving the new message, so repeating "yes" keeps its context
        history = await _history(db, conv) if conv else []
        is_new = conv is None
        if conv is None:
            # Always a server-made id: ids chosen by the browser can clash between users
            conv = Conversation(user_id=user.id, title=(agent_name or message)[:80], is_group=False,
                                agent_id=agents[0].id if agents else None)
            db.add(conv)
            await db.flush()
        db.add(DBMessage(conversation_id=conv.id, sender_type="user", sender_id=user.id,
                         sender_name=user.full_name or "You", content=message))
        conv.updated_at = func.now()
        await db.commit()

    names = [await _speaker(a, "", user.id) for a in agents] or [
        await _speaker(None, "" if conv.is_group else (agent_name or ""), user.id)]
    notes = [f"- [{n.category}] {n.title}: {n.content or ''}" for n in await memory.recall(user.id, message)]
    return Turn(user.id, conv.id, is_new, conv.is_group, message, history, names, provider, model, api_key, notes)


async def _save_reply(turn: Turn, who: Speaker, text: str, artifacts: list[dict]) -> None:
    try:
        async with SessionLocal() as db:
            db.add(DBMessage(conversation_id=turn.conversation_id, sender_type="agent", sender_id=who.id,
                             sender_name=who.name, content=text, artifacts=artifacts or None))
            await db.execute(update(Conversation).where(Conversation.id == turn.conversation_id).values(updated_at=func.now()))
            await db.commit()
    except Exception:
        log.exception("could not save a reply")


def _sse(ev: dict) -> str:
    return f"data: {json.dumps(ev, ensure_ascii=False)}\n\n"


async def stream(turn: Turn) -> AsyncIterator[str]:
    if turn.is_new:
        yield _sse({"type": "conversation", "id": turn.conversation_id})
    options = candidates(turn.provider, turn.model, turn.api_key)
    contributions: list[str] = []

    for who in turn.speakers:
        tag = {"agent_id": who.id, "agent_name": who.name, "avatar": who.avatar}
        yield _sse({"type": "agent_start", **tag})
        system = who.system
        if turn.is_group:
            system += "\n\nYou are one of several agents in this group chat. Add what the others have not said; do not repeat them."
        if turn.notes:
            system += "\n\nNotes from this user's earlier chats that may be relevant:\n" + "\n".join(turn.notes)
        messages = [Message(role="system", content=system), *turn.history, Message(role="user", content=turn.message)]
        if contributions:
            messages[-1].content += "\n\nWhat the other agents have already answered:\n" + "\n\n".join(contributions)

        text, artifacts, saved = "", [], False
        try:
            async for ev in run_with_fallback(options, messages, who.tools, turn.user_id):
                if ev["type"] == "delta":
                    text += ev["delta"]
                elif ev["type"] == "artifact":
                    artifacts.append(ev["artifact"])
                yield _sse({**ev, **tag})
            saved = True
            await _save_reply(turn, who, text.strip(), artifacts)
        except LLMError as e:
            # A real error, shown as an error: never saved as if the agent had said it
            yield _sse({"type": "error", "message": e.user_message, **tag})
        except Exception:
            log.exception("chat turn failed")
            yield _sse({"type": "error", "message": "Something went wrong. Please try again.", **tag})
        finally:
            if not saved and (text.strip() or artifacts):  # stopped half-way: keep what was written
                _spawn(_save_reply(turn, who, text.strip(), artifacts))
        if saved:
            contributions.append(f"[{who.name}]: {text.strip()[:3000]}")
        yield _sse({"type": "agent_done", **tag})

    if contributions:
        _spawn(memory.learn(turn.user_id, turn.message, contributions[0].split("]: ", 1)[-1]))
    yield _sse({"done": True})
