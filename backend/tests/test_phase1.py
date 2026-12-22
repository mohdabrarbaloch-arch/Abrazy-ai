"""Phase 1: tools, integrations, automations, workers and chat do what they claim (F5-F18, S18, S23-S25)."""
from __future__ import annotations

import asyncio
import base64
import json
import time
import uuid
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.agents import orchestrator
from app.agents.llm import AnthropicAdapter, CompletionChunk, GeminiAdapter, LLMAdapter, LLMError, Message, OpenAIAdapter, ToolCall
from app.core.config import settings
from app.core.db import SessionLocal
from app.main import app
from app.models import Automation, Integration, MemoryNode, PendingAction, Task, User
from app.models import Message as DBMessage
from app.services import automations as auto_svc
from app.services import chat as chat_svc
from app.services import integrations as svc
from app.services.schedule import ScheduleError, check_interval, next_run, to_cron
from app.workers import jobs, scheduler


@pytest.fixture(scope="module")
def c():
    with TestClient(app) as client:
        yield client


def _user(c: TestClient) -> tuple[str, dict]:
    email = f"p1-{uuid.uuid4().hex[:8]}@example.com"
    uid = c.post("/api/auth/register", json={"email": email, "password": "password123"}).json()["id"]
    tok = c.post("/api/auth/login", json={"email": email, "password": "password123"}).json()["access_token"]
    return uid, {"Authorization": f"Bearer {tok}"}


def run(coro):
    return asyncio.run(coro)


async def _one(model, ident):
    async with SessionLocal() as db:
        return await db.get(model, ident)


class FakeModel(LLMAdapter):
    """Plays back a script: each item is one model turn (text, tool calls, or an exception)."""

    provider = "fake"
    native_tools = True

    def __init__(self, *turns, native=True, delay=0.0):
        self.turns, self.native_tools, self.delay = list(turns), native, delay
        self.seen: list[list[Message]] = []
        self.tools_offered: list = []

    async def list_models(self):
        return []

    async def complete(self, messages, model=None, tools=None, stream=True):
        self.seen.append([Message(m.role, m.content, m.tool_call_id, m.tool_calls, m.name) for m in messages])
        self.tools_offered.append([t["name"] for t in tools or []])
        turn = self.turns.pop(0) if self.turns else "done"
        if self.delay:
            await asyncio.sleep(self.delay)
        if isinstance(turn, Exception):
            raise turn
        for part in turn if isinstance(turn, list) else [turn]:
            yield CompletionChunk(tool_calls=[part]) if isinstance(part, ToolCall) else CompletionChunk(delta=part)


def use_model(monkeypatch, *models: FakeModel):
    pick = lambda *a, **k: [(m, None) for m in models]  # noqa: E731
    monkeypatch.setattr(chat_svc, "candidates", pick)
    monkeypatch.setattr(orchestrator, "candidates", pick)


def fake_http(monkeypatch, handler):
    """Answer every outgoing AsyncClient request with `handler`, and record the requests."""
    sent: list[httpx.Request] = []

    def handle(req: httpx.Request) -> httpx.Response:
        sent.append(req)
        return handler(req)

    real = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **k: real(transport=httpx.MockTransport(handle), **k))
    return sent


def events(resp) -> list[dict]:
    assert resp.status_code == 200, resp.text
    return [json.loads(line[5:]) for line in resp.text.splitlines() if line.startswith("data:")]


def chat(c, h, **body) -> list[dict]:
    return events(c.post("/api/tasks/chat/stream", json=body, headers=h))


def text_of(evs) -> str:
    return "".join(e.get("delta", "") for e in evs if e.get("type") == "delta")


# --- Integrations: nothing is "connected" unless the provider says so (S18) --------------------------

def test_connect_rejects_a_bad_token_and_saves_nothing(c, monkeypatch):
    _, h = _user(c)
    fake_http(monkeypatch, lambda r: httpx.Response(200, json={"ok": False, "error": "invalid_auth"}))
    r = c.post("/api/integrations/slack/connect", json={"api_key": "xoxb-wrong-token"}, headers=h)
    assert r.status_code == 422 and "not valid" in r.json()["detail"]
    assert c.get("/api/integrations/connected", headers=h).json()["total"] == 0


def _connect_slack(c, h, monkeypatch):
    with monkeypatch.context() as m:
        sent = fake_http(m, lambda r: httpx.Response(200, json={"ok": True, "team": "Robo", "user": "bot"}))
        r = c.post("/api/integrations/slack/connect", json={"api_key": "xoxb-real-token"}, headers=h)
        assert r.status_code == 200, r.text
        assert sent[0].headers["authorization"] == "Bearer xoxb-real-token"


def test_token_is_encrypted_in_the_database(c, monkeypatch):
    uid, h = _user(c)
    _connect_slack(c, h, monkeypatch)

    async def stored():
        async with SessionLocal() as db:
            return (await db.execute(select(Integration).where(Integration.user_id == uid))).scalar_one()

    row = run(stored())
    assert "xoxb" not in row.access_token
    assert run(svc._token(uid, "slack")) == "xoxb-real-token"
    assert c.post("/api/integrations/slack/disconnect", headers=h).status_code == 200
    assert run(stored()).access_token is None


def test_unsupported_apps_cannot_be_connected(c):
    _, h = _user(c)
    assert c.post("/api/integrations/shopify/connect", json={"api_key": "x" * 20}, headers=h).status_code == 404
    assert c.put("/api/integrations/slack/tools", json={"enabled_tools": ["post_slack"]}, headers=h).status_code == 409
    ids = {p["id"] for p in c.get("/api/integrations/catalog", headers=h).json()["providers"]}
    assert ids == {"gmail", "slack", "notion", "github"}


def test_oauth_cannot_attach_to_another_account(c, monkeypatch):
    monkeypatch.setattr(settings, "SLACK_CLIENT_ID", "cid")
    monkeypatch.setattr(settings, "SLACK_CLIENT_SECRET", "sec")
    _, attacker = _user(c)
    _, victim = _user(c)
    state = c.get("/api/integrations/slack/connect", headers=attacker).json()["state"]
    r = c.post("/api/integrations/slack/complete", json={"code": "abc", "state": state}, headers=victim)
    assert r.status_code == 403
    cb = c.get(f"/api/integrations/slack/callback?code=abc&state={state}", follow_redirects=False)
    assert cb.headers["location"].startswith(settings.FRONTEND_URL)


# --- Outside actions wait for approval and run exactly once (F9) --------------------------------------

def test_slack_message_needs_approval_then_is_really_sent_once(c, monkeypatch):
    _, h = _user(c)
    _connect_slack(c, h, monkeypatch)
    model = FakeModel(ToolCall("1", "post_slack", {"channel": "#general", "text": "Salaam"}), "It is ready. Please approve it.")
    use_model(monkeypatch, model)
    sent = fake_http(monkeypatch, lambda r: httpx.Response(200, json={"ok": True, "channel": "C1", "ts": "1.2"}))

    evs = chat(c, h, message="post salaam in general")
    art = next(e["artifact"] for e in evs if e.get("type") == "artifact")
    assert art["type"] == "action" and sent == []  # nothing has left the server
    tool_result = next(m.content for m in model.seen[1] if m.role == "tool")
    assert '"sent": false' in tool_result

    r = c.post(f"/api/actions/{art['action_id']}/approve", headers=h).json()
    assert r["status"] == "done" and r["result"]["ts"] == "1.2"
    assert len(sent) == 1 and json.loads(sent[0].content) == {"channel": "#general", "text": "Salaam"}
    assert c.post(f"/api/actions/{art['action_id']}/approve", headers=h).json()["status"] == "done"
    assert len(sent) == 1, "a second click must not send it again"


def test_failed_send_is_reported_as_failed(c, monkeypatch):
    _, h = _user(c)
    _connect_slack(c, h, monkeypatch)
    use_model(monkeypatch, FakeModel(ToolCall("1", "post_slack", {"channel": "#x", "text": "hi"}), "ok"))
    fake_http(monkeypatch, lambda r: httpx.Response(200, json={"ok": False, "error": "not_in_channel"}))
    art = next(e["artifact"] for e in chat(c, h, message="post hi") if e.get("type") == "artifact")
    r = c.post(f"/api/actions/{art['action_id']}/approve", headers=h).json()
    assert r["status"] == "failed" and "invite the bot" in r["result"]["error"]


def test_actions_are_private_rejectable_and_expire(c, monkeypatch):
    uid, h = _user(c)
    _, other = _user(c)
    _connect_slack(c, h, monkeypatch)
    sent = fake_http(monkeypatch, lambda r: httpx.Response(200, json={"ok": True}))

    async def make(age=timedelta(0)):
        async with SessionLocal() as db:
            a = PendingAction(user_id=uid, tool="post_slack", args={"channel": "#a", "text": "t"}, summary="s",
                              status="pending", created_at=datetime.now(timezone.utc) - age)
            db.add(a)
            await db.commit()
            return a.id

    a1, a2 = run(make()), run(make(timedelta(hours=25)))
    assert c.post(f"/api/actions/{a1}/approve", headers=other).status_code == 404
    assert c.post(f"/api/actions/{a1}/reject", headers=h).json()["status"] == "rejected"
    assert c.post(f"/api/actions/{a1}/approve", headers=h).json()["status"] == "rejected"
    assert c.post(f"/api/actions/{a2}/approve", headers=h).json()["status"] == "expired"
    assert sent == []


def test_tool_says_not_connected_instead_of_pretending(c, monkeypatch):
    uid, _ = _user(c)
    from app.agents.tools import get_tool

    for name in ("send_email", "post_slack", "notion_write", "github_create_issue"):
        out = json.loads(run(get_tool(name).run({}, user_id=uid)))
        assert out["ok"] is False and "not connected" in out["error"]


def test_gmail_sends_a_real_message_and_refreshes_the_login(c, monkeypatch):
    uid, _ = _user(c)

    async def save():
        async with SessionLocal() as db:
            await svc.save(db, uid, "gmail", token="old", refresh_token="refresh-1", account="a@b.co", expires_in=-10)

    run(save())

    def answer(r: httpx.Request):
        if "oauth2.googleapis.com" in str(r.url):
            assert b"refresh-1" in r.content
            return httpx.Response(200, json={"access_token": "new", "expires_in": 3600})
        return httpx.Response(200, json={"id": "m1"})

    sent = fake_http(monkeypatch, answer)
    out = run(svc.send_email(uid, {"to": "x@example.com", "subject": "Hi\nBcc: evil@example.com", "body": "سلام"}))
    assert out["message_id"] == "m1" and sent[1].headers["authorization"] == "Bearer new"
    import email
    from email import policy

    msg = email.message_from_bytes(base64.urlsafe_b64decode(json.loads(sent[1].content)["raw"]), policy=policy.default)
    assert msg["To"] == "x@example.com" and msg["Bcc"] is None and msg.get_content().strip() == "سلام"


def test_notion_and_github_requests(c, monkeypatch):
    uid, _ = _user(c)

    async def save():
        async with SessionLocal() as db:
            await svc.save(db, uid, "notion", token="n", account="w")
            await svc.save(db, uid, "github", token="g", account="u")

    run(save())
    sent = fake_http(monkeypatch, lambda r: httpx.Response(200, json=(
        {"results": [{"id": "parent"}]} if r.url.path.endswith("/search")
        else {"url": "https://notion.so/p", "id": "p"} if "notion" in r.url.host
        else {"html_url": "https://github.com/o/r/issues/1", "number": 1})))
    assert run(svc.notion_write(uid, {"title": "T", "content": "a\n\n" + "b" * 4000}))["url"] == "https://notion.so/p"
    body = json.loads(sent[1].content)
    assert body["parent"] == {"page_id": "parent"} and len(body["children"]) == 4
    assert run(svc.github_create_issue(uid, {"repo": "https://github.com/o/r", "title": "Bug"}))["number"] == 1
    with pytest.raises(svc.IntegrationError):
        run(svc.github_create_issue(uid, {"repo": "../../user", "title": "x"}))


# --- Schedules (F11, F12) ----------------------------------------------------------------------------

@pytest.mark.parametrize("text,cron", [
    ("Daily at 09:00", "0 9 * * *"), ("Daily at 09:00 AM", "0 9 * * *"), ("Daily at 00:00 (Midnight)", "0 0 * * *"),
    ("Daily at 9 pm", "0 21 * * *"), ("Daily at 12:30 am", "30 0 * * *"),
    ("Every 4 Hours", "0 */4 * * *"), ("Every 6 hours", "0 */6 * * *"), ("Every 30 minutes", "*/30 * * * *"),
    ("Weekly on Monday", "0 9 * * mon"), ("Weekly on Friday at 17:30", "30 17 * * fri"), ("Weekdays at 08:15", "15 8 * * mon-fri"),
    ("45 9 14 8 *", "45 9 14 8 *"), ("Run now", ""),
])
def test_schedule_text(text, cron):
    assert to_cron(text) == cron


@pytest.mark.parametrize("bad", ["whenever", "Custom schedule", "99 9 * * *", "* * * *", "Every 7 hours", "Daily at 25:00", "0 9 * * 9"])
def test_bad_schedules_are_refused(bad):
    with pytest.raises(ScheduleError):
        to_cron(bad)


def test_next_run_uses_the_users_timezone_and_standard_weekdays():
    t = datetime(2026, 12, 22, 12, 0, tzinfo=timezone.utc)  # a Tuesday
    assert next_run("0 9 * * *", "Asia/Karachi", t) == datetime(2026, 12, 23, 4, 0, tzinfo=timezone.utc)
    assert next_run("0 9 * * 1", "UTC", t).strftime("%a") == "Mon"  # cron 1 = Monday, 0 and 7 = Sunday
    assert next_run("0 9 * * 0", "UTC", t).strftime("%a") == next_run("0 9 * * 7", "UTC", t).strftime("%a") == "Sun"
    assert next_run("0 9 * * 1-5", "UTC", datetime(2026, 12, 25, 10, tzinfo=timezone.utc)).strftime("%a") == "Mon"
    # New York clocks go forward on 8 March 2026: still 9:00 local
    before = next_run("0 9 * * *", "America/New_York", datetime(2026, 3, 7, 0, tzinfo=timezone.utc))
    after = next_run("0 9 * * *", "America/New_York", datetime(2026, 3, 8, 6, tzinfo=timezone.utc))
    assert (before.hour, after.hour) == (14, 13)
    with pytest.raises(ScheduleError):
        check_interval("*/5 * * * *", "UTC", 15)


def _automation(c, h, **kw):
    body = {"title": "Report", "schedule_cron": "Daily at 09:00", "timezone": "Asia/Karachi", "prompt_template": "Write it", **kw}
    r = c.post("/api/automations", json=body, headers=h)
    assert r.status_code == 201, r.text
    return r.json()


async def _make_due(ident):
    async with SessionLocal() as db:
        (await db.get(Automation, ident)).next_run_at = datetime.now(timezone.utc) - timedelta(hours=30)
        await db.commit()


async def _drain():
    while jobs._running:
        await asyncio.sleep(0.02)


def test_due_automation_runs_once_even_with_two_schedulers(c, monkeypatch):
    _, h = _user(c)
    a = _automation(c, h)
    assert a["schedule_cron"] == "0 9 * * *" and a["next_run_at"]
    use_model(monkeypatch, FakeModel("Here is the report.", "second run"))

    async def go():
        await _make_due(a["id"])
        first, second = await asyncio.gather(scheduler.tick(), scheduler.tick())
        await _drain()
        return (first + second).count(a["id"])

    assert run(go()) == 1, "a run missed 30 hours ago happens once, in one instance"
    now = next(x for x in c.get("/api/automations", headers=h).json() if x["id"] == a["id"])
    assert now["last_status"] == "success" and now["last_result"] == "Here is the report."
    assert datetime.fromisoformat(now["next_run_at"]) > datetime.now(timezone.utc)
    conv = next(x for x in c.get("/api/conversations", headers=h).json() if x["title"] == "Automation: Report")
    assert c.get(f"/api/conversations/{conv['id']}/messages", headers=h).json()[-1]["content"] == "Here is the report."


def test_failed_run_is_reported_and_pauses_after_five(c, monkeypatch):
    _, h = _user(c)
    a = _automation(c, h)
    use_model(monkeypatch, FakeModel(*[LLMError("groq", "secret-key-in-body", 401)] * 6))
    for i in range(5):
        r = c.post(f"/api/automations/{a['id']}/run", headers=h)
        assert r.status_code == 502 and "rejected the API key" in r.json()["detail"] and "secret" not in r.text
    now = c.get("/api/automations", headers=h).json()[0]
    assert now["last_status"] == "failed" and now["is_active"] is False and "Paused after 5" in now["last_error"]
    assert now["last_result"] is None
    assert not [x for x in c.get("/api/conversations", headers=h).json() if x["title"].startswith("Automation")]
    assert c.patch(f"/api/automations/{a['id']}/toggle", headers=h).json()["next_run_at"]


def test_paused_and_manual_automations_do_not_run(c, monkeypatch):
    _, h = _user(c)
    paused, manual = _automation(c, h), _automation(c, h, schedule_cron="Run now")
    c.patch(f"/api/automations/{paused['id']}/toggle", headers=h)
    use_model(monkeypatch, FakeModel())

    async def go():
        started = await scheduler.tick(datetime.now(timezone.utc) + timedelta(days=3))
        await _drain()
        return started

    assert not {paused["id"], manual["id"]} & set(run(go()))


def test_automation_validation_and_limits(c, monkeypatch):
    _, h = _user(c)
    for bad in ({"schedule_cron": "sometimes"}, {"schedule_cron": "*/5 * * * *"}, {"timezone": "Mars/Base"}):
        r = c.post("/api/automations", headers=h, json={"title": "xx", "prompt_template": "p", **bad})
        assert r.status_code == 422, r.text
    monkeypatch.setattr(settings, "MAX_AUTOMATIONS_PER_USER", 1)
    _automation(c, h)
    assert c.post("/api/automations", headers=h, json={"title": "xx", "prompt_template": "p"}).status_code == 409


def test_old_text_schedules_are_understood(c):
    uid, _ = _user(c)

    async def go():
        async with SessionLocal() as db:
            good = Automation(user_id=uid, title="old", schedule_cron="Every 4 Hours", prompt_template="p")
            bad = Automation(user_id=uid, title="odd", schedule_cron="Custom schedule", prompt_template="p")
            db.add_all([good, bad])
            await db.commit()
        await scheduler._plan_unplanned(datetime.now(timezone.utc))
        return await _one(Automation, good.id), await _one(Automation, bad.id)

    good, bad = run(go())
    assert good.schedule_cron == "0 */4 * * *" and good.next_run_at
    assert bad.is_active is False and "do not understand" in bad.last_error


# --- Workers (F6-F8, F13) ------------------------------------------------------------------------------

async def _task(uid, **kw) -> str:
    async with SessionLocal() as db:
        t = Task(owner_id=uid, title="t", **{"status": "pending", **kw})
        db.add(t)
        await db.commit()
        return t.id


def test_many_jobs_in_one_worker_process(c, monkeypatch):
    """asyncio.run() per job broke the second one; the worker now keeps one loop."""
    from app.workers import tasks as worker

    uid, _ = _user(c)
    use_model(monkeypatch, FakeModel("one", "two", "three"))
    ids = [run(_task(uid)) for _ in range(3)]
    for i in ids:
        worker.run_job("task", i)
    assert [(run(_one(Task, i))).output["result"] for i in ids] == ["one", "two", "three"]


def test_task_runs_once_and_reports_failure(c, monkeypatch):
    uid, _ = _user(c)
    model = FakeModel("answer", LLMError("groq", "x", 429))
    use_model(monkeypatch, model)

    async def go():
        a, b = await _task(uid), await _task(uid)
        await asyncio.gather(jobs.run_task(a), jobs.run_task(a), jobs.run_task(a))
        await jobs.run_task(b)
        return await _one(Task, a), await _one(Task, b)

    a, b = run(go())
    assert len(model.seen) == 2 and a.status == "success" and a.output["result"] == "answer"
    assert b.status == "failed" and "rate-limiting" in b.error and b.output == {}


def test_cancel_really_stops_the_work(c, monkeypatch):
    uid, h = _user(c)
    monkeypatch.setattr(jobs, "CANCEL_CHECK_SECONDS", 0.05)
    use_model(monkeypatch, FakeModel("too late", delay=5))

    async def start():
        from sqlalchemy import update

        ident = await _task(uid)
        work = asyncio.create_task(jobs.run_task(ident))
        await asyncio.sleep(0.3)
        assert (await _one(Task, ident)).status == "running"
        async with SessionLocal() as db:
            await db.execute(update(Task).where(Task.id == ident).values(status="cancelled"))
            await db.commit()
        t0 = time.monotonic()
        await work
        return ident, time.monotonic() - t0

    ident, took = run(start())
    assert took < 2
    t = run(_one(Task, ident))
    assert t.status == "cancelled" and not t.output
    assert c.post(f"/api/tasks/{ident}/cancel", headers=h).status_code == 409


def test_work_left_by_a_crash_is_cleaned_up(c, monkeypatch):
    uid, _ = _user(c)
    use_model(monkeypatch, FakeModel("recovered"))
    old = datetime.now(timezone.utc) - timedelta(hours=1)

    async def go():
        stuck = await _task(uid, status="running", started_at=old)
        waiting = await _task(uid, created_at=old)
        await scheduler._recover(datetime.now(timezone.utc))
        await _drain()
        return await _one(Task, stuck), await _one(Task, waiting)

    stuck, waiting = run(go())
    assert stuck.status == "failed" and "restarted" in stuck.error
    assert waiting.status == "success"


def test_live_updates_reach_the_browser(c, monkeypatch):
    """F5-F7: create a task, open the WebSocket, get events until the end."""
    _, h = _user(c)
    use_model(monkeypatch, FakeModel("hello world", delay=0.3))
    task = c.post("/api/tasks", json={"title": "t", "description": "d"}, headers=h).json()
    token = h["Authorization"].split()[1]
    got = []
    with c.websocket_connect(f"/ws/tasks/{task['id']}?token={token}") as ws:
        while not got or got[-1]["type"] != "done":
            got.append(ws.receive_json())
    assert got[-1]["state"] == "success" and got[-1]["message"] == "hello world"
    # connecting after the end still gives the result
    with c.websocket_connect(f"/ws/tasks/{task['id']}?token={token}") as ws:
        late = [ws.receive_json(), ws.receive_json()]
    assert late[-1]["type"] == "done" and late[-1]["message"] == "hello world"


# --- Chat (F15-F18) ---------------------------------------------------------------------------------------

def test_new_chat_gets_a_server_id_and_keeps_history_with_repeated_messages(c, monkeypatch):
    _, h = _user(c)
    model = FakeModel("Shall I continue?", "Part two. More?", "Part three.")
    use_model(monkeypatch, model)
    cid = next(e["id"] for e in chat(c, h, message="tell me a story", conversation_id="1") if e.get("type") == "conversation")
    assert len(cid) == 36
    chat(c, h, message="yes", conversation_id=cid)
    chat(c, h, message="yes", conversation_id=cid)
    said = [(m.role, m.content) for m in model.seen[2] if m.role != "system"]
    assert said == [("user", "tell me a story"), ("assistant", "Shall I continue?"), ("user", "yes"),
                    ("assistant", "Part two. More?"), ("user", "yes")]
    assert [m["content"] for m in c.get(f"/api/conversations/{cid}/messages", headers=h).json()][-1] == "Part three."


def test_same_fallback_id_does_not_collide_between_users(c, monkeypatch):
    _, a = _user(c)
    _, b = _user(c)
    use_model(monkeypatch, FakeModel("x", "y"))
    ids = {next(e["id"] for e in chat(c, h, message="hello there", conversation_id="1") if e.get("type") == "conversation") for h in (a, b)}
    assert len(ids) == 2


def _agent(c, h, **kw):
    r = c.post("/api/agents", json={"name": f"A{uuid.uuid4().hex[:6]}", **kw}, headers=h)
    assert r.status_code == 201, r.text
    return r.json()


def test_agent_only_gets_its_own_tools_and_can_take_several_steps(c, monkeypatch):
    _, h = _user(c)
    agent = _agent(c, h, tools=["image_generate"])
    conv = c.post("/api/conversations", json={"agent_id": agent["id"]}, headers=h).json()
    model = FakeModel(ToolCall("1", "web_search", {"query": "x"}), ["Drawing. ", ToolCall("2", "image_generate", {"prompt": "cat"})],
                      ToolCall("3", "image_generate", {"prompt": "dog"}), "Two pictures.")
    use_model(monkeypatch, model)
    evs = chat(c, h, message="draw", conversation_id=conv["id"])
    assert model.tools_offered[0] == ["image_generate"]
    denied = next(e for e in evs if e.get("type") == "tool_done" and e["tool"] == "web_search")
    assert "not available" in denied["result"]
    assert [e["artifact"]["title"] for e in evs if e.get("type") == "artifact"] == ["cat", "dog"]
    assert text_of(evs) == "Drawing. \n\nTwo pictures."
    saved = c.get(f"/api/conversations/{conv['id']}/messages", headers=h).json()[-1]
    assert len(saved["artifacts"]) == 2


def test_tool_loop_stops(c, monkeypatch):
    _, h = _user(c)
    model = FakeModel(*[ToolCall(str(i), "image_generate", {"prompt": "again"}) for i in range(settings.MAX_TOOL_STEPS)], "Enough.")
    use_model(monkeypatch, model)
    assert text_of(chat(c, h, message="loop forever")) == "Enough."
    assert model.tools_offered[-1] == []


def test_text_tools_for_local_models_are_hidden_from_the_user(c, monkeypatch):
    _, h = _user(c)
    model = FakeModel(["Let me draw. <<to", 'ol {"name": "image_generate", "args": {"prompt": "a >> b"}}', ">> trailing guess"],
                      ["1 << 2 is true"], native=False)
    use_model(monkeypatch, model)
    evs = chat(c, h, message="draw a cat")
    assert text_of(evs) == "Let me draw. \n\n1 << 2 is true"
    assert next(e for e in evs if e.get("type") == "artifact")["artifact"]["title"] == "a >> b"


def test_model_failure_is_an_error_not_an_answer(c, monkeypatch):
    _, h = _user(c)
    use_model(monkeypatch, FakeModel(LLMError("groq", "key gsk_secret is bad", 401)))
    evs = chat(c, h, message="hello friend")
    err = next(e for e in evs if e.get("type") == "error")
    assert "API key" in err["message"] and "gsk_secret" not in json.dumps(evs)
    cid = next(e["id"] for e in evs if e.get("type") == "conversation")
    assert [m["sender_type"] for m in c.get(f"/api/conversations/{cid}/messages", headers=h).json()] == ["user"]


def test_falls_back_to_another_provider_but_never_with_the_users_own_key(c, monkeypatch):
    _, h = _user(c)
    use_model(monkeypatch, FakeModel(LLMError("groq", "down", 503)), FakeModel("from the second"))
    assert text_of(chat(c, h, message="hello again")) == "from the second"
    monkeypatch.undo()
    monkeypatch.setattr(settings, "GROQ_API_KEY", "gsk_server")
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "AIza_server")
    monkeypatch.setattr(settings, "LLM_PROVIDER", "groq")
    assert [a.provider for a, _ in orchestrator.candidates("groq")] == ["groq", "gemini"]
    own = orchestrator.candidates("openai", "gpt-x", "sk-users-own-key")
    assert [(a.provider, a.api_key) for a, _ in own] == [("openai", "sk-users-own-key")]
    # asked for a provider we have no key for: use one we have, with ITS model name
    assert [(a.provider, m) for a, m in orchestrator.candidates("anthropic", "claude-haiku-5-5")][0] == ("groq", None)


def test_group_chat_agents_see_each_other(c, monkeypatch):
    _, h = _user(c)
    a, b = _agent(c, h), _agent(c, h)
    conv = c.post("/api/conversations", json={"title": "g", "is_group": True, "member_agent_ids": [a["id"], b["id"]]}, headers=h).json()
    model = FakeModel("First opinion.", "Second opinion.")
    use_model(monkeypatch, model)
    evs = chat(c, h, message="what do you think?", conversation_id=conv["id"])
    assert [e["agent_id"] for e in evs if e.get("type") == "agent_start"] == [a["id"], b["id"]]
    assert "First opinion." in model.seen[1][-1].content


def test_memory_is_relevant_and_private(c, monkeypatch):
    uid, h = _user(c)
    other, _ = _user(c)

    async def seed():
        async with SessionLocal() as db:
            db.add_all([MemoryNode(user_id=uid, title="Pump warranty", category="Work", content="one year replacement"),
                        MemoryNode(user_id=uid, title="Holiday photos", category="Life", content="beach"),
                        MemoryNode(user_id=other, title="Pump warranty secret", category="Work", content="OTHER-USER")])
            await db.commit()

    run(seed())
    model = FakeModel("One year.")
    use_model(monkeypatch, model)
    chat(c, h, message="how long is the pump warranty?")
    system = " ".join(m.content for m in model.seen[0] if m.role == "system")
    assert "one year replacement" in system and "beach" not in system and "OTHER-USER" not in system


# --- Provider formats: tool calls and results must round-trip ----------------------------------------------

HISTORY = [
    Message("system", "S1"), Message("system", "S2"), Message("user", "q"),
    Message("assistant", "", tool_calls=[ToolCall("c1", "f", {"a": 1}, {"thoughtSignature": "sig"}), ToolCall("c2", "g", {})]),
    Message("tool", "r1", tool_call_id="c1", name="f"), Message("tool", "r2", tool_call_id="c2", name="g"),
]


async def _collect(adapter, messages=HISTORY, **k):
    text, calls = "", []
    async for ch in adapter.complete(messages, **k):
        text += ch.delta
        calls += ch.tool_calls or []
    return text, calls


def _sse(*items) -> httpx.Response:
    return httpx.Response(200, text="".join(f"data: {json.dumps(i)}\n\n" for i in items) + "data: [DONE]\n\n")


def test_openai_format(monkeypatch):
    sent = fake_http(monkeypatch, lambda r: _sse(
        {"choices": [{"delta": {"content": "Hi"}}]},
        {"choices": [{"delta": {"tool_calls": [{"index": 0, "id": "x", "function": {"name": "f", "arguments": '{"a"'}}]}}]},
        {"choices": [{"delta": {"tool_calls": [{"index": 0, "function": {"arguments": ": 2}"}}]}}]}))
    text, calls = run(_collect(OpenAIAdapter("sk-x"), tools=[{"name": "f", "description": "", "parameters": {}}]))
    assert text == "Hi" and (calls[0].id, calls[0].arguments) == ("x", {"a": 2})
    msgs = json.loads(sent[0].content)["messages"]
    assert [m["role"] for m in msgs] == ["system", "system", "user", "assistant", "tool", "tool"]
    assert msgs[3]["tool_calls"][0]["id"] == msgs[4]["tool_call_id"] == "c1"


def test_anthropic_format(monkeypatch):
    sent = fake_http(monkeypatch, lambda r: _sse(
        {"type": "content_block_start", "index": 0, "content_block": {"type": "tool_use", "id": "t1", "name": "f"}},
        {"type": "content_block_delta", "index": 0, "delta": {"type": "input_json_delta", "partial_json": '{"a": 1}'}},
        {"type": "content_block_start", "index": 1, "content_block": {"type": "tool_use", "id": "t2", "name": "g"}}))
    _, calls = run(_collect(AnthropicAdapter("sk-ant-x")))
    assert [(x.id, x.arguments) for x in calls] == [("t1", {"a": 1}), ("t2", {})]
    body = json.loads(sent[0].content)
    assert body["system"] == "S1\n\nS2" and [m["role"] for m in body["messages"]] == ["user", "assistant", "user"]
    assert [b["tool_use_id"] for b in body["messages"][2]["content"]] == ["c1", "c2"]


def test_gemini_format_and_key_not_in_url(monkeypatch):
    sent = fake_http(monkeypatch, lambda r: _sse({"candidates": [{"content": {"parts": [
        {"text": "hidden", "thought": True}, {"functionCall": {"name": "f", "args": {"a": 1}}, "thoughtSignature": "abc"}]}}]}))
    text, calls = run(_collect(GeminiAdapter("AIzaSECRET")))
    assert text == "" and calls[0].extra == {"thoughtSignature": "abc"}
    assert "AIzaSECRET" not in str(sent[0].url) and sent[0].headers["x-goog-api-key"] == "AIzaSECRET"
    body = json.loads(sent[0].content)
    assert body["system_instruction"]["parts"][0]["text"] == "S1\n\nS2"
    assert body["contents"][1]["parts"][0]["thoughtSignature"] == "sig"
    assert body["contents"][2]["parts"][1]["functionResponse"]["name"] == "g"


def test_retired_model_falls_back_to_the_default(monkeypatch):
    def answer(r):
        if "old-model" in str(r.url):
            return httpx.Response(404, json={"error": {"message": "model old-model is not found"}})
        return _sse({"candidates": [{"content": {"parts": [{"text": "ok"}]}}]})

    fake_http(monkeypatch, answer)
    assert run(_collect(GeminiAdapter("k"), model="old-model"))[0] == "ok"


# --- Accounts (S23-S25) ---------------------------------------------------------------------------------------

def test_squatted_account_is_taken_back_by_the_real_owner(c, monkeypatch):
    """Someone registers your email with a password, then you sign in with a verified method."""
    monkeypatch.setattr(settings, "MAGIC_LINK_DEBUG", True)
    email = f"owner-{uuid.uuid4().hex[:8]}@example.com"
    c.post("/api/auth/register", json={"email": email, "password": "attacker-pass"})
    tok = c.post("/api/auth/login", json={"email": email, "password": "attacker-pass"}).json()
    old = {"Authorization": f"Bearer {tok['access_token']}"}
    key = c.post("/api/api-keys", json={"label": "x"}, headers=old).json()["key"]

    link = c.post("/api/auth/magic-link", json={"email": email}).json()["dev_link"].split("token=")[1]
    new = c.post("/api/auth/magic-link/verify", json={"token": link}).json()
    assert c.get("/api/auth/me", headers={"Authorization": f"Bearer {new['access_token']}"}).status_code == 200
    assert c.get("/api/auth/me", headers=old).status_code == 401
    assert c.post("/api/auth/refresh", json={"refresh_token": tok["refresh_token"]}).status_code == 401
    assert c.get("/api/auth/me", headers={"X-API-Key": key}).status_code == 401
    assert c.post("/api/auth/login", json={"email": email, "password": "attacker-pass"}).status_code == 401


def test_password_guessing_is_slowed_down(c):
    email = f"guess-{uuid.uuid4().hex[:8]}@example.com"
    codes = [c.post("/api/auth/login", json={"email": email, "password": "wrong-pass"}).status_code for _ in range(12)]
    assert codes[:10] == [401] * 10 and codes[10:] == [429] * 2


def test_logout_everywhere(c):
    _, h = _user(c)
    assert c.post("/api/auth/logout-all", headers=h).status_code == 204
    assert c.get("/api/auth/me", headers=h).status_code == 401


def test_models_list_is_honest(c, monkeypatch):
    for k in ("GROQ_API_KEY", "OPENAI_API_KEY", "ANTHROPIC_API_KEY"):
        monkeypatch.setattr(settings, k, None)
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "AIza_real")
    monkeypatch.setattr(settings, "LLM_PROVIDER", "groq")
    d = c.get("/api/models").json()
    assert d["default_provider"] == "gemini"
    assert {m["provider"]: m["available"] for m in d["models"]} == {
        "groq": False, "gemini": True, "openai": False, "anthropic": False, "ollama": False}


def test_shared_external_tools_are_off_by_default(monkeypatch):
    from app.mcp.client import AbrazyMCPClient

    monkeypatch.setenv("COMPOSIO_API_KEY", "x")
    assert settings.MCP_SHARED_TOOLS_ENABLED is False
    assert AbrazyMCPClient().composio_client is None
