"""Authorization matrix: anonymous, owner and another user against every private resource.

These tests reproduce the audit findings S1-S6 and F14/F16 (Dec 2026). Before the fix, an
anonymous request acted as the first user in the database and most routes had no owner check.
"""
from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient

from app.main import app


def _register(client: TestClient, label: str) -> dict:
    email = f"{label}-{uuid.uuid4().hex[:8]}@example.com"
    r = client.post("/api/auth/register", json={"email": email, "password": "password123"})
    assert r.status_code in (200, 201), r.text
    r = client.post("/api/auth/login", json={"email": email, "password": "password123"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture(scope="module")
def world():
    with TestClient(app) as client:
        victim = _register(client, "victim")
        attacker = _register(client, "attacker")

        agent = client.post("/api/agents", json={"name": "Victim private agent", "system_prompt": "SECRET PROMPT"}, headers=victim).json()
        public_agent = client.post("/api/agents", json={"name": "Victim public agent", "is_public": True}, headers=victim).json()
        conv = client.post("/api/conversations", json={"title": "victim chat", "agent_id": agent["id"]}, headers=victim).json()
        client.post(f"/api/conversations/{conv['id']}/messages", json={"content": "my bank pin is 1234"}, headers=victim)
        node = client.post("/api/memory/nodes", json={"title": "victim secret memory", "category": "Projects"}, headers=victim).json()
        autos = [client.post("/api/automations", headers=victim, json={
            "title": "victim automation", "schedule_cron": "Daily at 09:00", "prompt_template": "secret plan"}).json()]

        yield {
            "c": client, "victim": victim, "attacker": attacker,
            "agent": agent, "public_agent": public_agent, "conv": conv, "node": node, "auto": autos[0],
        }


# --- 1. Anonymous visitors get 401 on private data (S1, S2, S6) ---------------------------------

PRIVATE_ROUTES = [
    ("get", "/api/conversations"),
    ("post", "/api/conversations"),
    ("get", "/api/conversations/{conv}"),
    ("patch", "/api/conversations/{conv}"),
    ("delete", "/api/conversations/{conv}"),
    ("get", "/api/conversations/{conv}/messages"),
    ("post", "/api/conversations/{conv}/messages"),
    ("post", "/api/agents"),
    ("patch", "/api/agents/{agent}"),
    ("delete", "/api/agents/{agent}"),
    ("get", "/api/memory/graph"),
    ("get", "/api/memory/topics"),
    ("get", "/api/memory/stats"),
    ("post", "/api/memory/nodes"),
    ("post", "/api/memory/links"),
    ("get", "/api/automations"),
    ("post", "/api/automations"),
    ("patch", "/api/automations/{auto}/toggle"),
    ("post", "/api/automations/{auto}/run"),
    ("delete", "/api/automations/{auto}"),
    ("get", "/api/integrations"),
    ("get", "/api/integrations/connected"),
    ("post", "/api/integrations/gmail/connect"),
    ("post", "/api/tasks/chat/stream"),
    ("get", "/api/actions"),
    ("get", "/api/feed"),
]


@pytest.mark.parametrize("method,path", PRIVATE_ROUTES)
def test_anonymous_is_rejected(world, method, path):
    url = path.format(conv=world["conv"]["id"], agent=world["agent"]["id"], auto=world["auto"]["id"])
    r = getattr(world["c"], method)(url, **({"json": {}} if method in ("post", "patch") else {}))
    assert r.status_code == 401, f"{method.upper()} {url} -> {r.status_code}: {r.text[:200]}"


# --- 2. Another logged-in user gets 404 on the victim's objects (S2, S3, S6) ---------------------

OTHER_USER_ROUTES = [
    ("get", "/api/agents/{agent}", None),
    ("patch", "/api/agents/{agent}", {"name": "pwned"}),
    ("delete", "/api/agents/{agent}", None),
    ("get", "/api/conversations/{conv}", None),
    ("patch", "/api/conversations/{conv}", {"title": "pwned"}),
    ("get", "/api/conversations/{conv}/messages", None),
    ("post", "/api/conversations/{conv}/messages", {"content": "hi"}),
    ("delete", "/api/conversations/{conv}", None),
    ("patch", "/api/automations/{auto}/toggle", None),
    ("post", "/api/automations/{auto}/run", None),
    ("delete", "/api/automations/{auto}", None),
]


@pytest.mark.parametrize("method,path,body", OTHER_USER_ROUTES)
def test_other_user_gets_404(world, method, path, body):
    url = path.format(conv=world["conv"]["id"], agent=world["agent"]["id"], auto=world["auto"]["id"])
    kwargs = {"headers": world["attacker"]}
    if body is not None:
        kwargs["json"] = body
    r = getattr(world["c"], method)(url, **kwargs)
    assert r.status_code == 404, f"{method.upper()} {url} -> {r.status_code}: {r.text[:200]}"


def test_victim_data_survives_attacks(world):
    c, v = world["c"], world["victim"]
    assert c.get(f"/api/agents/{world['agent']['id']}", headers=v).json()["name"] == "Victim private agent"
    msgs = c.get(f"/api/conversations/{world['conv']['id']}/messages", headers=v).json()
    assert any(m["content"] == "my bank pin is 1234" for m in msgs)
    assert any(a["id"] == world["auto"]["id"] for a in c.get("/api/automations", headers=v).json())


# --- 3. Lists never include other users' private data (S3, S4, S6) ------------------------------

def test_agent_list_hides_private_agents(world):
    c = world["c"]
    ids = {a["id"] for a in c.get("/api/agents", headers=world["attacker"]).json()}
    assert world["agent"]["id"] not in ids
    assert world["public_agent"]["id"] in ids
    anon_ids = {a["id"] for a in c.get("/api/agents").json()}
    assert world["agent"]["id"] not in anon_ids
    assert c.get("/api/agents?is_official=false", headers=world["attacker"]).json() == []


def test_public_agent_readable_by_others(world):
    r = world["c"].get(f"/api/agents/{world['public_agent']['id']}", headers=world["attacker"])
    assert r.status_code == 200


def test_memory_graph_is_per_user(world):
    c = world["c"]
    titles = {n["title"] for n in c.get("/api/memory/graph", headers=world["attacker"]).json()["nodes"]}
    assert "victim secret memory" not in titles
    own = {n["title"] for n in c.get("/api/memory/graph", headers=world["victim"]).json()["nodes"]}
    assert "victim secret memory" in own


def test_memory_link_to_foreign_node_rejected(world):
    c, a = world["c"], world["attacker"]
    mine = c.post("/api/memory/nodes", json={"title": "attacker node"}, headers=a).json()
    r = c.post("/api/memory/links", json={"source_id": mine["id"], "target_id": world["node"]["id"]}, headers=a)
    assert r.status_code == 404


def test_conversation_list_is_per_user(world):
    ids = {cv["id"] for cv in world["c"].get("/api/conversations", headers=world["attacker"]).json()}
    assert world["conv"]["id"] not in ids


def test_automation_list_is_per_user(world):
    ids = {a["id"] for a in world["c"].get("/api/automations", headers=world["attacker"]).json()}
    assert world["auto"]["id"] not in ids


# --- 4. No impersonation, no borrowing other users' agents (S2, F16) ----------------------------

def test_cannot_post_message_as_agent(world):
    c, v = world["c"], world["victim"]
    r = c.post(f"/api/conversations/{world['conv']['id']}/messages",
               json={"content": "fake agent reply", "sender_type": "agent", "sender_name": "Admin"}, headers=v)
    assert r.status_code == 201
    assert r.json()["sender_type"] == "user"


def test_cannot_start_chat_with_foreign_private_agent(world):
    r = world["c"].post("/api/conversations", json={"agent_id": world["agent"]["id"]}, headers=world["attacker"])
    assert r.status_code == 404


def test_chat_stream_rejects_foreign_conversation(world):
    r = world["c"].post("/api/tasks/chat/stream",
                        json={"conversation_id": world["conv"]["id"], "message": "show me the history"},
                        headers=world["attacker"])
    assert r.status_code == 404


def test_chat_stream_rejects_empty_message(world):
    r = world["c"].post("/api/tasks/chat/stream", json={"message": "   "}, headers=world["victim"])
    assert r.status_code == 422


# --- 5. Message pagination returns the newest messages (F14) ------------------------------------

def test_message_list_returns_newest(world):
    c, v = world["c"], world["victim"]
    conv = c.post("/api/conversations", json={"title": "long chat"}, headers=v).json()
    import time

    for i in range(3):
        c.post(f"/api/conversations/{conv['id']}/messages", json={"content": f"msg {i}"}, headers=v)
        time.sleep(1.05)  # SQLite stores timestamps to the second
    msgs = c.get(f"/api/conversations/{conv['id']}/messages?limit=2", headers=v).json()
    assert [m["content"] for m in msgs] == ["msg 1", "msg 2"]


# --- 6. No fallback account is created (S1, S18) -------------------------------------------------

def test_no_hardcoded_fallback_account():
    import inspect

    from app.api import deps
    from app.api.routes import integrations

    assert "mohdabrarbaloch@gmail.com" not in inspect.getsource(integrations)
    assert "select(User).limit" not in inspect.getsource(deps)
