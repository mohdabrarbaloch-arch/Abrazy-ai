"""Phase 0 part 2: auth flows (S7-S11, S21), SSRF (S12), webhooks/Stripe/WebSocket (S13-S15),
startup secret check (S16), chat input (S17), rate limiter (F2-F4)."""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import time
import uuid

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.api.deps import rate_limiter
from app.core.config import Settings, check_security_settings, settings
from app.main import app


def _email(label: str) -> str:
    return f"{label}-{uuid.uuid4().hex[:8]}@example.com"


def _login(c: TestClient, email: str, password: str = "password123") -> dict:
    r = c.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return r.json()


def _user(c: TestClient, label: str = "u") -> tuple[str, dict]:
    email = _email(label)
    assert c.post("/api/auth/register", json={"email": email, "password": "password123"}).status_code == 201
    tokens = _login(c, email)
    return email, {"Authorization": f"Bearer {tokens['access_token']}"}


@pytest.fixture(scope="module")
def c():
    with TestClient(app) as client:
        yield client


# --- S7: login never creates accounts; emails are case-insensitive -------------------------------

def test_login_unknown_email_does_not_create_account(c):
    email = _email("ghost")
    r = c.post("/api/auth/login", json={"email": email, "password": "whatever1"})
    assert r.status_code == 401
    assert r.json()["detail"] == "Incorrect email or password"
    # the address is still free, so nothing was created
    assert c.post("/api/auth/register", json={"email": email, "password": "password123"}).status_code == 201


def test_wrong_password_same_message_as_unknown_email(c):
    email, _ = _user(c, "wrongpw")
    r = c.post("/api/auth/login", json={"email": email, "password": "nope-nope-nope"})
    assert r.status_code == 401 and r.json()["detail"] == "Incorrect email or password"


def test_email_is_case_insensitive(c):
    base = _email("Case").replace("case", "CaSe")
    assert c.post("/api/auth/register", json={"email": base, "password": "password123"}).status_code == 201
    assert c.post("/api/auth/register", json={"email": base.lower(), "password": "password123"}).status_code == 409
    _login(c, base.lower())


def test_refresh_rejects_access_token(c):
    email, _ = _user(c, "refresh")
    tokens = _login(c, email)
    assert c.post("/api/auth/refresh", json={"refresh_token": tokens["access_token"]}).status_code == 401
    assert c.post("/api/auth/refresh", json={"refresh_token": tokens["refresh_token"]}).status_code == 200


# --- S21: the old Google-derived password no longer works ----------------------------------------

def test_legacy_google_password_refused(c):
    from app.core.db import SessionLocal
    from app.core.security import hash_password
    from app.models import User

    email = _email("googler")

    async def make():
        async with SessionLocal() as db:
            db.add(User(email=email, hashed_password=hash_password("google_1234567890"), full_name="G"))
            await db.commit()

    asyncio.run(make())
    r = c.post("/api/auth/login", json={"email": email, "password": "google_1234567890"})
    assert r.status_code == 401
    assert "Google" in r.json()["detail"]
    r = c.post("/api/auth/register", json={"email": _email("x"), "password": "google_99999999"})
    assert r.status_code == 422


class _FakeResp:
    def __init__(self, status: int, data: dict):
        self.status_code, self._data = status, data

    def json(self):
        return self._data


def _fake_google(monkeypatch, status: int, data: dict):
    import app.api.routes.auth as auth_mod

    class FakeClient:
        def __init__(self, *a, **k):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def get(self, url, params=None, headers=None):
            assert "tokeninfo" in url
            return _FakeResp(status, data)

    monkeypatch.setattr(auth_mod.httpx, "AsyncClient", FakeClient)
    monkeypatch.setattr(settings, "GOOGLE_CLIENT_ID", "our-client-id")


def test_google_token_from_other_app_refused(c, monkeypatch):
    _fake_google(monkeypatch, 200, {"aud": "someone-elses-app", "email": _email("g"), "email_verified": "true"})
    assert c.post("/api/auth/google/token", json={"access_token": "x" * 20}).status_code == 401


def test_google_token_unverified_email_refused(c, monkeypatch):
    _fake_google(monkeypatch, 200, {"aud": "our-client-id", "email": _email("g"), "email_verified": "false"})
    assert c.post("/api/auth/google/token", json={"access_token": "x" * 20}).status_code == 401


def test_google_token_valid_signs_in(c, monkeypatch):
    _fake_google(monkeypatch, 200, {"aud": "our-client-id", "email": _email("g"), "email_verified": "true"})
    r = c.post("/api/auth/google/token", json={"access_token": "x" * 20})
    assert r.status_code == 200 and r.json()["access_token"]


# --- S8, S9: magic links ---------------------------------------------------------------------------

def test_magic_link_not_returned_without_debug(c, monkeypatch):
    monkeypatch.setattr(settings, "MAGIC_LINK_DEBUG", False)
    monkeypatch.setattr(settings, "RESEND_API_KEY", None)
    r = c.post("/api/auth/magic-link", json={"email": _email("m")})
    assert r.status_code == 503
    assert "dev_link" not in r.text


def test_magic_link_debug_never_in_production(c, monkeypatch):
    monkeypatch.setattr(settings, "MAGIC_LINK_DEBUG", True)
    monkeypatch.setattr(settings, "RESEND_API_KEY", None)
    monkeypatch.setattr(settings, "ENVIRONMENT", "staging")
    r = c.post("/api/auth/magic-link", json={"email": _email("m")})
    assert r.status_code == 503 and "dev_link" not in r.text


def test_magic_link_single_use(c, monkeypatch):
    monkeypatch.setattr(settings, "MAGIC_LINK_DEBUG", True)
    r = c.post("/api/auth/magic-link", json={"email": _email("m")})
    assert r.status_code == 200
    token = r.json()["dev_link"].split("token=")[1]
    assert c.post("/api/auth/magic-link/verify", json={"token": token}).status_code == 200
    assert c.post("/api/auth/magic-link/verify", json={"token": token}).status_code == 401
    # GET (as an email scanner would do) cannot consume a link
    assert c.get(f"/api/auth/magic-link/verify?token={token}").status_code == 405


def test_magic_link_token_is_not_a_bearer_token(c, monkeypatch):
    monkeypatch.setattr(settings, "MAGIC_LINK_DEBUG", True)
    token = c.post("/api/auth/magic-link", json={"email": _email("m")}).json()["dev_link"].split("token=")[1]
    assert c.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401


# --- S10: OAuth state and login codes -------------------------------------------------------------

def test_oauth_callback_rejects_forged_state(c):
    r = c.get("/api/auth/oauth/github/callback?code=abc&state=forged", follow_redirects=False)
    assert r.status_code in (302, 307)
    assert "error=invalid_state" in r.headers["location"]
    assert "access_token" not in r.headers["location"]


def test_oauth_state_for_other_provider_rejected(c):
    from app.core.security import create_signed_value

    state = create_signed_value("oauth_state", {"provider": "google"})
    r = c.get(f"/api/auth/oauth/github/callback?code=abc&state={state}", follow_redirects=False)
    assert "error=invalid_state" in r.headers["location"]


def test_login_code_single_use(c):
    from app.api.routes.auth import _issue_single_use
    from app.core.db import SessionLocal
    from app.models import User
    from sqlalchemy import select

    email, _ = _user(c, "oauth")

    async def make():
        async with SessionLocal() as db:
            u = (await db.execute(select(User).where(User.email == email))).scalar_one()
            return await _issue_single_use(db, "login_code", 2, user_id=u.id)

    code = asyncio.run(make())
    assert c.post("/api/auth/oauth/exchange", json={"login_code": code}).status_code == 200
    assert c.post("/api/auth/oauth/exchange", json={"login_code": code}).status_code == 401


# --- S12: SSRF -------------------------------------------------------------------------------------

@pytest.mark.parametrize("url", [
    "http://127.0.0.1:8000/",
    "http://localhost/",
    "http://169.254.169.254/latest/meta-data/",
    "http://10.0.0.5/",
    "http://192.168.1.1/",
    "http://[::1]/",
    "http://0.0.0.0/",
    "http://127.0.0.1:11434/api/tags",
    "ftp://example.com/file",
    "http://user:pass@8.8.8.8/",
    "http://8.8.8.8:6379/",
])
def test_ssrf_blocked(url):
    from app.agents.safe_fetch import BlockedURL, check_url

    with pytest.raises(BlockedURL):
        asyncio.run(check_url(url))


def test_public_ip_allowed():
    from app.agents.safe_fetch import check_url

    assert asyncio.run(check_url("https://8.8.8.8/")) == "https://8.8.8.8/"


def test_read_url_tool_refuses_metadata_address():
    import json

    from app.agents.tools import get_tool

    out = json.loads(asyncio.run(get_tool("read_url").run({"url": "http://169.254.169.254/latest/"})))
    assert out["ok"] is False and "not allowed" in out["error"]


# --- S13: signed webhooks --------------------------------------------------------------------------

@pytest.fixture
def fake_verify(monkeypatch):
    from app.services import integrations as svc

    async def ok(provider, token):
        return "Test workspace"

    monkeypatch.setattr(svc, "verify_token", ok)


def test_webhooks_require_valid_signature(c, fake_verify):
    _, h = _user(c, "hook")
    integ = c.post("/api/integrations/slack/connect", json={"api_key": "xoxb-test-token"}, headers=h)
    assert integ.status_code in (200, 201), integ.text
    integ_id = next(i["id"] for i in c.get("/api/integrations", headers=h).json() if i["provider"] == "slack")
    info = c.post(f"/api/integrations/{integ_id}/webhook-secret", headers=h).json()
    body = b'{"event": "ping"}'

    assert c.post(f"/api/webhooks/{integ_id}", content=body).status_code == 401
    bad = {"X-Abrazy-Signature": "sha256=" + "0" * 64}
    assert c.post(f"/api/webhooks/{integ_id}", content=body, headers=bad).status_code == 401
    # old provider-name route cannot target someone's integration
    assert c.post("/api/webhooks/slack", content=body).status_code == 401
    good = {"X-Abrazy-Signature": "sha256=" + hmac.new(info["secret"].encode(), body, hashlib.sha256).hexdigest()}
    r = c.post(f"/api/webhooks/{integ_id}", content=body, headers=good)
    assert r.status_code == 200 and r.json()["task_id"]


def test_other_user_cannot_rotate_webhook_secret(c, fake_verify):
    _, owner = _user(c, "owner")
    _, other = _user(c, "other")
    c.post("/api/integrations/notion/connect", json={"api_key": "secret_test_token"}, headers=owner)
    integ_id = next(i["id"] for i in c.get("/api/integrations", headers=owner).json() if i["provider"] == "notion")
    assert c.post(f"/api/integrations/{integ_id}/webhook-secret", headers=other).status_code == 404


# --- S14: Stripe signatures ------------------------------------------------------------------------

def _stripe_header(secret: str, payload: bytes, ts: int) -> str:
    sig = hmac.new(secret.encode(), f"{ts}.".encode() + payload, hashlib.sha256).hexdigest()
    return f"t={ts},v1={sig}"


def test_stripe_signature_checks():
    from fastapi import HTTPException

    from app.api.routes.billing import verify_stripe_signature

    payload, secret, now = b'{"type":"x"}', "whsec_test", int(time.time())
    verify_stripe_signature(payload, _stripe_header(secret, payload, now), secret, now=now)
    with pytest.raises(HTTPException):
        verify_stripe_signature(payload, _stripe_header("wrong", payload, now), secret, now=now)
    with pytest.raises(HTTPException):
        verify_stripe_signature(payload, _stripe_header(secret, payload, now - 3600), secret, now=now)
    with pytest.raises(HTTPException):
        verify_stripe_signature(payload, "", secret, now=now)


def test_stripe_webhook_rejects_unsigned(c, monkeypatch):
    monkeypatch.setattr(settings, "STRIPE_WEBHOOK_SECRET", "whsec_test")
    r = c.post("/api/billing/webhook", content=b'{"type":"checkout.session.completed","data":{"object":{}}}')
    assert r.status_code == 400


# --- S15: WebSocket ownership ------------------------------------------------------------------------

def test_websocket_only_for_task_owner(c):
    owner_email, owner = _user(c, "wsowner")
    _, other = _user(c, "wsother")
    task = c.post("/api/tasks", json={"title": "t", "description": "d"}, headers=owner).json()
    other_token = other["Authorization"].split()[1]
    with pytest.raises(WebSocketDisconnect):
        with c.websocket_connect(f"/ws/tasks/{task['id']}?token={other_token}") as ws:
            ws.receive_text()
    refresh_token = _login(c, owner_email)["refresh_token"]
    with pytest.raises(WebSocketDisconnect):
        with c.websocket_connect(f"/ws/tasks/{task['id']}?token={refresh_token}") as ws:
            ws.receive_text()


# --- S16: weak secret blocks startup outside development ------------------------------------------

def test_security_settings_check():
    assert check_security_settings(Settings(SECRET_KEY="change-me-in-production-please"))
    assert check_security_settings(Settings(SECRET_KEY="short"))
    assert not check_security_settings(Settings(SECRET_KEY="x" * 40, MAGIC_LINK_DEBUG=False))


def test_startup_refuses_default_secret_in_production(monkeypatch):
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(settings, "SECRET_KEY", "change-me-in-production-please")
    with pytest.raises(RuntimeError, match="SECRET_KEY"):
        with TestClient(app):
            pass


# --- S17: chat input validation --------------------------------------------------------------------

def test_chat_rejects_unknown_provider_and_huge_message(c):
    _, h = _user(c, "chat")
    assert c.post("/api/tasks/chat/stream", json={"message": "hi", "provider": "evil"}, headers=h).status_code == 422
    assert c.post("/api/tasks/chat/stream", json={"message": "x" * 20_001}, headers=h).status_code == 413


# --- F2-F4: rate limiter -----------------------------------------------------------------------------

@pytest.fixture
def tight_limit(monkeypatch):
    monkeypatch.setattr(rate_limiter, "per_minute", 3)
    rate_limiter.hits.clear()
    yield
    rate_limiter.hits.clear()


def test_rate_limit_returns_429_with_cors(c, tight_limit):
    origin = {"Origin": "http://localhost:3000"}
    codes = [c.get("/api/health", headers=origin) for _ in range(5)]
    assert [r.status_code for r in codes] == [200, 200, 200, 429, 429]
    assert codes[-1].headers.get("retry-after")
    assert codes[-1].headers.get("access-control-allow-origin") == "http://localhost:3000"


def test_rate_limit_is_per_user(c, monkeypatch):
    _, a = _user(c, "rla")
    _, b = _user(c, "rlb")
    monkeypatch.setattr(rate_limiter, "per_minute", 3)
    rate_limiter.hits.clear()
    try:
        assert [c.get("/api/health", headers=a).status_code for _ in range(4)][-1] == 429
        assert c.get("/api/health", headers=b).status_code == 200
    finally:
        rate_limiter.hits.clear()


def test_forwarded_for_only_trusted_when_enabled(monkeypatch):
    from app.api.deps import client_ip

    class Req:
        headers = {"x-forwarded-for": "203.0.113.9, 10.0.0.1"}
        client = type("C", (), {"host": "10.0.0.1"})()

    monkeypatch.setattr(settings, "TRUST_PROXY_HEADERS", False)
    assert client_ip(Req()) == "10.0.0.1"
    monkeypatch.setattr(settings, "TRUST_PROXY_HEADERS", True)
    monkeypatch.setattr(settings, "CLIENT_IP_HEADER", None)
    # the left entry is whatever the client sent: never trust it
    assert client_ip(Req()) == "10.0.0.1"
    Req.headers = {**Req.headers, "cf-connecting-ip": "198.51.100.7"}
    monkeypatch.setattr(settings, "CLIENT_IP_HEADER", "CF-Connecting-IP")
    assert client_ip(Req()) == "198.51.100.7"


def test_idle_keys_are_evicted():
    from app.api.deps import RateLimiter

    rl = RateLimiter(per_minute=10)
    now = time.time()
    for i in range(100):
        rl._hit_memory(f"ip:{i}", now - 120)
    rl._last_sweep = now - 120
    rl._hit_memory("ip:new", now)
    assert len(rl.hits) == 1


# --- F28: realtime hub import (every background task crashed with AttributeError) ---------------

def test_hub_imports_are_the_hub_object():
    from app.realtime import ws
    from app.realtime.hub import _Hub
    from app.workers import jobs

    assert isinstance(ws.hub, _Hub) and jobs.hub is ws.hub
