"""Re-audit, 22 Dec 2026: S22 (public feed leaked private chats), S20 (API keys), route auth inventory."""
from __future__ import annotations

import asyncio
import uuid

import pytest
from fastapi.testclient import TestClient

from app.api.deps import get_current_user, get_optional_user
from app.core.db import SessionLocal
from app.main import app
from app.models import Automation, Message, User


@pytest.fixture(scope="module")
def c():
    with TestClient(app) as client:
        yield client


def _user(c: TestClient) -> tuple[str, dict]:
    email = f"re-{uuid.uuid4().hex[:8]}@example.com"
    uid = c.post("/api/auth/register", json={"email": email, "password": "password123"}).json()["id"]
    tok = c.post("/api/auth/login", json={"email": email, "password": "password123"}).json()["access_token"]
    return uid, {"Authorization": f"Bearer {tok}"}


# Every route anyone may call without logging in. Adding a public route must be a deliberate edit here.
PUBLIC = {
    "/", "/api/health", "/api/models",
    "/api/auth/register", "/api/auth/login", "/api/auth/refresh", "/api/auth/google/token",
    "/api/auth/oauth/{provider}/connect", "/api/auth/oauth/{provider}/callback", "/api/auth/oauth/exchange",
    "/api/auth/magic-link", "/api/auth/magic-link/verify",
    "/api/agents/marketplace", "/api/agents/teams/marketplace", "/api/agents/teams/templates",
    "/api/webhooks/{integration_id}",  # signed
    "/api/billing/plans", "/api/billing/webhook",  # webhook is signed
    "/api/integrations/{provider}/callback",  # signed state
    "/ws/tasks/{task_id}",  # checks its own token
}


def test_every_route_requires_login_unless_listed():
    def calls(dep):
        out = set()
        for d in dep.dependencies:
            out |= {d.call} | calls(d)
        return out

    unprotected = {
        r.path for r in app.routes
        if hasattr(r, "dependant") and not ({get_current_user, get_optional_user} & calls(r.dependant))
    }
    assert unprotected - PUBLIC == set()


def test_feed_requires_login_and_is_per_user(c):
    uid, victim = _user(c)
    _, other = _user(c)
    conv = c.post("/api/conversations", json={"title": "salary"}, headers=victim).json()

    async def seed():
        async with SessionLocal() as db:
            db.add(Message(conversation_id=conv["id"], sender_type="user", sender_name="Me", content="q"))
            await db.flush()
            db.add(Message(conversation_id=conv["id"], sender_type="agent", sender_name="Bot", content="PRIVATE-ANSWER"))
            from datetime import datetime, timezone
            db.add(Automation(user_id=uid, title="PRIVATE-AUTO", last_result="PRIVATE-RESULT",
                              last_run_at=datetime.now(timezone.utc)))
            await db.commit()

    asyncio.run(seed())
    assert c.get("/api/feed").status_code == 401
    assert "PRIVATE" not in c.get("/api/feed", headers=other).text
    own = c.get("/api/feed", headers=victim).text
    assert "PRIVATE-ANSWER" in own and "PRIVATE-RESULT" in own


def test_api_key_login_works_and_respects_disabled_users(c):
    uid, h = _user(c)
    key = c.post("/api/api-keys", json={"label": "ci"}, headers=h).json()["key"]
    assert c.get("/api/auth/me", headers={"X-API-Key": key}).status_code == 200
    assert c.get("/api/auth/me", headers={"X-API-Key": key[:-2] + "zz"}).status_code == 401

    async def disable():
        async with SessionLocal() as db:
            (await db.get(User, uid)).is_active = False
            await db.commit()

    asyncio.run(disable())
    assert c.get("/api/auth/me", headers={"X-API-Key": key}).status_code == 401


def test_gemini_key_is_not_in_the_url():
    import inspect

    from app.agents.llm import GeminiAdapter

    assert "key={self.api_key}" not in inspect.getsource(GeminiAdapter)
