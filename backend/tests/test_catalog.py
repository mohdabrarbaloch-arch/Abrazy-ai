"""Official agents and teams are real, and no screen is filled with invented data."""
from __future__ import annotations

import asyncio
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.agents.catalog import AGENTS, STARTERS, SYSTEM_EMAIL, TEAMS, sync_catalog, team_templates
from app.agents.tools import get_tool
from app.core.db import SessionLocal
from app.main import app
from app.models import Agent, User
from tests.test_phase1 import FakeModel, _user, chat, use_model


@pytest.fixture(scope="module")
def c():
    with TestClient(app) as client:
        yield client


def test_catalog_is_consistent():
    ids = [a["id"] for a in AGENTS]
    assert len(ids) == len(set(ids)) and len({a["name"] for a in AGENTS}) == len(ids)
    assert all(len(i) <= 36 for i in ids) and all(len(a["avatar"]) <= 500 for a in AGENTS)
    assert all(get_tool(t) for a in AGENTS for t in a["tools"])
    assert set(STARTERS) <= set(ids) and all(set(t["members"]) <= set(ids) for t in TEAMS)


def test_official_agents_are_in_the_database_once(c):
    asyncio.run(sync_catalog())
    asyncio.run(sync_catalog())

    async def counts():
        async with SessionLocal() as db:
            return ((await db.execute(select(func.count()).select_from(Agent).where(Agent.is_official.is_(True)))).scalar(),
                    (await db.execute(select(func.count()).select_from(User).where(User.email == SYSTEM_EMAIL))).scalar())

    assert asyncio.run(counts()) == (len(AGENTS), 1)
    assert len(c.get("/api/agents?is_official=true").json()) == len(AGENTS)


def test_nobody_can_use_the_system_account(c):
    for password in ("!", "password123"):
        assert c.post("/api/auth/login", json={"email": SYSTEM_EMAIL, "password": password}).status_code in (401, 403, 422)
    _, h = _user(c)
    assert c.delete("/api/agents/agent_assistant", headers=h).status_code == 404
    assert c.patch("/api/agents/agent_assistant", json={"name": "hacked"}, headers=h).status_code == 404


def test_new_user_starts_with_real_agents_in_order(c):
    _, h = _user(c)
    convs = c.get("/api/conversations", headers=h).json()
    assert [x["agent_id"] for x in convs] == STARTERS
    assert len(c.get("/api/conversations", headers=h).json()) == len(STARTERS)


def test_team_chat_has_its_members(c, monkeypatch):
    _, h = _user(c)
    team = next(t for t in c.get("/api/agents/teams/templates").json() if t["id"] == "team_research")
    ids = [m["id"] for m in team["members"]]
    conv = c.post("/api/conversations", json={"title": team["name"], "is_group": True, "member_agent_ids": ids}, headers=h).json()
    assert conv["member_agent_ids"] == ids
    model = FakeModel("facts", "numbers", "report")
    use_model(monkeypatch, model)
    evs = chat(c, h, conversation_id=conv["id"], message="Study tea prices")
    assert [e["agent_name"] for e in evs if e.get("type") == "agent_start"] == [m["name"] for m in team["members"]]
    assert "Research Expert" in model.seen[0][0].content


def test_group_needs_a_real_agent(c):
    _, h = _user(c)
    r = c.post("/api/conversations", json={"title": "x", "is_group": True, "member_agent_ids": ["fe1", "u1"]}, headers=h)
    assert r.status_code == 422 and "at least one agent" in r.json()["detail"]


def test_picture_avatar_is_saved(c):
    _, h = _user(c)
    url = "https://api.dicebear.com/7.x/bottts/svg?seed=x&backgroundColor=fef3c7"
    r = c.post("/api/agents", json={"name": "Pic", "avatar": url}, headers=h)
    assert r.status_code == 201 and r.json()["avatar"] == url


def test_memory_and_feed_start_empty_and_fill_with_real_work(c, monkeypatch):
    _, h = _user(c)
    c.get("/api/conversations", headers=h)  # starter greetings must not show up as work
    assert c.get("/api/memory/graph", headers=h).json()["nodes"] == []
    assert c.get("/api/memory/topics", headers=h).json()["topics"] == []
    assert c.get("/api/feed", headers=h).json() == []
    use_model(monkeypatch, FakeModel("Real answer"))
    chat(c, h, message=f"hello {uuid.uuid4().hex[:4]}")
    assert [i["content"] for i in c.get("/api/feed", headers=h).json()] == ["Real answer"]


def test_team_templates_show_public_fields_only():
    assert set(team_templates()[0]["members"][0]) == {"id", "name", "avatar", "description"}


def test_web_search_does_not_block_other_users(monkeypatch):
    import time

    from app.agents import tools

    monkeypatch.setattr(tools, "_search_web", lambda q: time.sleep(0.5) or [{"title": "T", "href": "https://x.test", "body": "B"}])

    async def go():
        ticks = 0
        job = asyncio.create_task(get_tool("web_search").run({"query": "tea"}))
        while not job.done():
            await asyncio.sleep(0.05)
            ticks += 1
        return ticks, job.result()

    ticks, out = asyncio.run(go())
    assert ticks >= 5 and '"https://x.test"' in out


def test_text_tool_calls_accept_common_argument_names(c, monkeypatch):
    for key in ("args", "arguments", "parameters"):
        _, h = _user(c)
        model = FakeModel('<<tool {"name": "read_url", "%s": {"url": "http://127.0.0.1/"}}>>' % key, "done", native=False)
        use_model(monkeypatch, model)
        evs = chat(c, h, message="read it")
        assert [e["args"] for e in evs if e.get("type") == "tool_start"] == [{"url": "http://127.0.0.1/"}], key


def test_improve_message_uses_the_model_and_keeps_text_on_failure(c, monkeypatch):
    from app.agents.llm import LLMError
    from app.api.routes import abrazy_studio

    _, h = _user(c)
    model = FakeModel("Better message", LLMError("fake", "down", 503))
    monkeypatch.setattr(abrazy_studio, "candidates", lambda: [(model, None)])
    r = c.post("/api/enhance-prompt", json={"prompt": "help"}, headers=h)
    assert r.json() == {"original_prompt": "help", "enhanced_prompt": "Better message"}
    assert c.post("/api/enhance-prompt", json={"prompt": "help"}, headers=h).status_code == 503
    assert c.post("/api/enhance-prompt", json={"prompt": ""}, headers=h).status_code == 422


def test_notes_can_be_added_and_deleted_only_by_their_owner(c):
    _, h = _user(c)
    _, other = _user(c)
    note = c.post("/api/memory/nodes", json={"title": "Shop hours", "content": "10 to 8"}, headers=h)
    assert note.status_code == 201
    path = f"/api/memory/nodes/{note.json()['id']}"
    second = c.post("/api/memory/nodes", json={"title": "Second"}, headers=h).json()["id"]
    assert c.post("/api/memory/links", json={"source_id": note.json()["id"], "target_id": second}, headers=h).status_code == 200
    assert c.delete(path, headers=other).status_code == 404
    assert c.delete(path, headers=h).status_code == 204
    graph = c.get("/api/memory/graph", headers=h).json()
    assert [n["id"] for n in graph["nodes"]] == [second] and graph["links"] == []
    assert c.post("/api/memory/nodes", json={"title": "", "color": "red"}, headers=h).status_code == 422
