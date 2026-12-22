"""Real connections to outside apps: check the user's token, store it encrypted, call the API.

Only providers listed in PROVIDERS can be connected. Everything else is "coming soon" in the UI;
the old code marked any app as connected and pretended its tools worked.
"""
from __future__ import annotations

import base64
import re
import time
from dataclasses import dataclass
from email.message import EmailMessage
from typing import Any
from urllib.parse import urlencode

import httpx
from email_validator import EmailNotValidError, validate_email
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.attributes import flag_modified

from app.core.config import settings
from app.core.crypto import decrypt, encrypt
from app.core.db import SessionLocal
from app.models import Integration

TIMEOUT = httpx.Timeout(15)
NOTION_VERSION = "2022-06-28"


class IntegrationError(Exception):
    """Message is safe to show to the user."""


@dataclass(frozen=True)
class Provider:
    id: str
    name: str
    tools: tuple[str, ...]
    token_label: str | None = None  # None: cannot be connected by pasting a token
    token_help: str = ""
    oauth_url: str | None = None
    oauth_scope: str = ""

    @property
    def oauth_ready(self) -> bool:
        return bool(self.oauth_url and _client(self.id)[0] and _client(self.id)[1])


PROVIDERS: dict[str, Provider] = {p.id: p for p in (
    Provider("gmail", "Gmail", ("send_email",),
             oauth_url="https://accounts.google.com/o/oauth2/v2/auth",
             oauth_scope="openid email https://www.googleapis.com/auth/gmail.send"),
    Provider("slack", "Slack", ("post_slack",),
             token_label="Bot token (xoxb-...)",
             token_help="Create a Slack app with the chat:write scope, install it, then copy its Bot User OAuth Token.",
             oauth_url="https://slack.com/oauth/v2/authorize", oauth_scope="chat:write"),
    Provider("notion", "Notion", ("notion_write",),
             token_label="Internal integration secret",
             token_help="Create an internal integration in Notion, then share at least one page with it.",
             oauth_url="https://api.notion.com/v1/oauth/authorize"),
    Provider("github", "GitHub", ("github_list_issues", "github_create_issue"),
             token_label="Personal access token",
             token_help="A fine-grained token with Issues: read and write on the repositories you choose."),
)}


def _client(provider: str) -> tuple[str | None, str | None]:
    return {
        "gmail": (settings.GMAIL_CLIENT_ID, settings.GMAIL_CLIENT_SECRET),
        "slack": (settings.SLACK_CLIENT_ID, settings.SLACK_CLIENT_SECRET),
        "notion": (settings.NOTION_CLIENT_ID, settings.NOTION_CLIENT_SECRET),
    }.get(provider, (None, None))


async def _call(method: str, url: str, *, name: str, **kw: Any) -> dict:
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT) as c:
            r = await c.request(method, url, **kw)
    except httpx.HTTPError as e:
        raise IntegrationError(f"Could not reach {name}. Please try again.") from e
    try:
        data = r.json()
    except ValueError:
        data = {}
    if r.status_code == 401:
        raise IntegrationError(f"{name} rejected the saved login. Please connect {name} again.")
    if r.status_code >= 400:
        err = data.get("error") if isinstance(data, dict) else None
        detail = (err.get("message") if isinstance(err, dict) else err) or (data.get("message") if isinstance(data, dict) else None)
        raise IntegrationError(f"{name} refused the request: {detail or r.status_code}")
    return data if isinstance(data, dict) else {"items": data}


def _bearer(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def _slack_ok(data: dict) -> dict:
    if not data.get("ok"):  # Slack reports errors with HTTP 200
        code = data.get("error", "unknown_error")
        hint = {"channel_not_found": "channel not found", "not_in_channel": "invite the bot to that channel first",
                "invalid_auth": "the token is not valid", "missing_scope": "the token lacks the chat:write scope"}.get(code, code)
        raise IntegrationError(f"Slack refused the request: {hint}")
    return data


def _notion_headers(token: str) -> dict:
    return {**_bearer(token), "Notion-Version": NOTION_VERSION}


async def verify_token(provider: str, token: str) -> str:
    """Ask the provider who this token belongs to. Returns an account label, or raises."""
    if provider == "slack":
        d = _slack_ok(await _call("POST", "https://slack.com/api/auth.test", name="Slack", headers=_bearer(token)))
        return f"{d.get('team', 'Slack')} ({d.get('user', 'bot')})"
    if provider == "notion":
        d = await _call("GET", "https://api.notion.com/v1/users/me", name="Notion", headers=_notion_headers(token))
        return (d.get("bot") or {}).get("workspace_name") or d.get("name") or "Notion"
    if provider == "github":
        d = await _call("GET", "https://api.github.com/user", name="GitHub",
                        headers={**_bearer(token), "Accept": "application/vnd.github+json"})
        return d.get("login") or "GitHub"
    raise IntegrationError("This app cannot be connected with a token.")


async def find(db: AsyncSession, user_id: str, provider: str) -> Integration | None:
    return (await db.execute(
        select(Integration).where(Integration.user_id == user_id, Integration.provider == provider)
        .order_by(Integration.created_at.desc()).limit(1)
    )).scalar_one_or_none()


async def save(db: AsyncSession, user_id: str, provider: str, *, token: str, account: str,
               refresh_token: str | None = None, expires_in: int | None = None) -> Integration:
    integ = await find(db, user_id, provider)
    if integ is None:
        integ = Integration(user_id=user_id, provider=provider)
        db.add(integ)
    integ.status = "active"
    integ.access_token = encrypt(token)
    if refresh_token:
        integ.refresh_token = encrypt(refresh_token)
    integ.enabled_tools = list(PROVIDERS[provider].tools)
    integ.meta = {**(integ.meta or {}), "account": account,
                  "expires_at": time.time() + expires_in if expires_in else None}
    flag_modified(integ, "meta")
    await db.commit()
    await db.refresh(integ)
    return integ


def redirect_uri(provider: str) -> str:
    return f"{settings.BACKEND_URL}/api/integrations/{provider}/callback"


def oauth_start_url(provider: str, state: str) -> str:
    p = PROVIDERS[provider]
    params = {"client_id": _client(provider)[0], "redirect_uri": redirect_uri(provider), "state": state, "response_type": "code"}
    if p.oauth_scope:
        params["scope"] = p.oauth_scope
    if provider == "gmail":
        params |= {"access_type": "offline", "prompt": "consent"}  # otherwise Google sends no refresh token
    if provider == "notion":
        params["owner"] = "user"
    return f"{p.oauth_url}?{urlencode(params)}"


async def oauth_exchange(provider: str, code: str) -> dict:
    """Swap the one-time code for tokens. Returns kwargs for `save`."""
    cid, secret = _client(provider)
    if provider == "gmail":
        d = await _call("POST", "https://oauth2.googleapis.com/token", name="Google", data={
            "code": code, "client_id": cid, "client_secret": secret,
            "redirect_uri": redirect_uri(provider), "grant_type": "authorization_code"})
        if "gmail.send" not in d.get("scope", ""):
            raise IntegrationError("Permission to send email was not granted. Tick the Gmail box when Google asks.")
        info = await _call("GET", "https://www.googleapis.com/oauth2/v3/userinfo", name="Google", headers=_bearer(d["access_token"]))
        return {"token": d["access_token"], "refresh_token": d.get("refresh_token"), "expires_in": d.get("expires_in"),
                "account": info.get("email", "Gmail")}
    if provider == "slack":
        d = _slack_ok(await _call("POST", "https://slack.com/api/oauth.v2.access", name="Slack", data={
            "code": code, "client_id": cid, "client_secret": secret, "redirect_uri": redirect_uri(provider)}))
        return {"token": d["access_token"], "account": (d.get("team") or {}).get("name", "Slack")}
    if provider == "notion":
        d = await _call("POST", "https://api.notion.com/v1/oauth/token", name="Notion", auth=(cid or "", secret or ""), json={
            "grant_type": "authorization_code", "code": code, "redirect_uri": redirect_uri(provider)})
        return {"token": d["access_token"], "account": d.get("workspace_name") or "Notion"}
    raise IntegrationError("This app has no sign-in flow.")


async def _token(user_id: str, provider: str) -> str:
    name = PROVIDERS[provider].name
    async with SessionLocal() as db:
        integ = await find(db, user_id, provider)
        token = decrypt(integ.access_token) if integ and integ.status == "active" else None
        if not integ or not token:
            raise IntegrationError(f"{name} is not connected. Connect it under Connectors first.")
        expires = (integ.meta or {}).get("expires_at")
        if provider == "gmail" and expires and expires < time.time() + 60:
            refresh = decrypt(integ.refresh_token)
            if not refresh:
                raise IntegrationError("The Gmail login has expired. Please connect Gmail again.")
            cid, secret = _client("gmail")
            d = await _call("POST", "https://oauth2.googleapis.com/token", name="Gmail", data={
                "client_id": cid, "client_secret": secret, "refresh_token": refresh, "grant_type": "refresh_token"})
            token = d["access_token"]
            integ.access_token = encrypt(token)
            integ.meta = {**integ.meta, "expires_at": time.time() + d.get("expires_in", 3600)}
            flag_modified(integ, "meta")
            await db.commit()
        return token


async def enabled_tools(user_id: str) -> set[str]:
    """Tools from this user's connected apps that they have left switched on."""
    async with SessionLocal() as db:
        rows = (await db.execute(
            select(Integration).where(Integration.user_id == user_id, Integration.status == "active")
        )).scalars().all()
    out: set[str] = set()
    for r in rows:
        if r.provider in PROVIDERS and r.access_token:
            out |= set(r.enabled_tools or []) & set(PROVIDERS[r.provider].tools)
    return out


# --- the actual calls ------------------------------------------------------------------------------

def clean_email(args: dict) -> dict:
    to = str(args.get("to", "")).strip()
    try:
        to = validate_email(to, check_deliverability=False).normalized
    except EmailNotValidError:
        raise IntegrationError(f"'{to}' is not a valid email address.")
    subject = " ".join(str(args.get("subject", "")).split())[:250]
    body = str(args.get("body", "")).strip()[:50_000]
    if not subject or not body:
        raise IntegrationError("An email needs a subject and a body.")
    return {"to": to, "subject": subject, "body": body}


async def send_email(user_id: str, args: dict) -> dict:
    a = clean_email(args)
    token = await _token(user_id, "gmail")
    msg = EmailMessage()
    msg["To"], msg["Subject"] = a["to"], a["subject"]
    msg.set_content(a["body"])
    d = await _call("POST", "https://gmail.googleapis.com/gmail/v1/users/me/messages/send", name="Gmail",
                    headers=_bearer(token), json={"raw": base64.urlsafe_b64encode(msg.as_bytes()).decode()})
    return {"message_id": d.get("id"), "to": a["to"]}


def clean_slack(args: dict) -> dict:
    channel, text = str(args.get("channel", "")).strip()[:100], str(args.get("text", "")).strip()[:10_000]
    if not channel or not text:
        raise IntegrationError("A Slack message needs a channel and some text.")
    return {"channel": channel, "text": text}


async def post_slack(user_id: str, args: dict) -> dict:
    a = clean_slack(args)
    d = _slack_ok(await _call("POST", "https://slack.com/api/chat.postMessage", name="Slack",
                              headers=_bearer(await _token(user_id, "slack")), json=a))
    return {"channel": d.get("channel"), "ts": d.get("ts")}


def clean_notion(args: dict) -> dict:
    title = " ".join(str(args.get("title", "")).split())[:200]
    if not title:
        raise IntegrationError("A Notion page needs a title.")
    return {"title": title, "content": str(args.get("content") or "")[:50_000]}


async def notion_write(user_id: str, args: dict) -> dict:
    a = clean_notion(args)
    headers = _notion_headers(await _token(user_id, "notion"))
    found = await _call("POST", "https://api.notion.com/v1/search", name="Notion", headers=headers, json={
        "filter": {"property": "object", "value": "page"}, "page_size": 1,
        "sort": {"direction": "descending", "timestamp": "last_edited_time"}})
    pages = found.get("results") or []
    if not pages:
        raise IntegrationError("Notion has not shared any page with Abrazy. Open a page in Notion, then Connections > Abrazy.")
    # Notion allows 2000 characters per text item and 100 blocks per request
    chunks = [p[i:i + 1900] for p in a["content"].split("\n\n") if p.strip() for i in range(0, len(p), 1900)][:100]
    d = await _call("POST", "https://api.notion.com/v1/pages", name="Notion", headers=headers, json={
        "parent": {"page_id": pages[0]["id"]},
        "properties": {"title": {"title": [{"text": {"content": a["title"]}}]}},
        "children": [{"object": "block", "type": "paragraph",
                      "paragraph": {"rich_text": [{"type": "text", "text": {"content": c}}]}} for c in chunks]})
    return {"url": d.get("url"), "page_id": d.get("id")}


def _repo(args: dict) -> str:
    repo = str(args.get("repo", "")).strip().removeprefix("https://github.com/").strip("/")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9._-]+", repo) or repo.endswith(("/.", "/..")):
        raise IntegrationError("Give the repository as owner/name.")
    return repo


async def github_list_issues(user_id: str, args: dict) -> dict:
    repo = _repo(args)
    d = await _call("GET", f"https://api.github.com/repos/{repo}/issues", name="GitHub",
                    headers={**_bearer(await _token(user_id, "github")), "Accept": "application/vnd.github+json"},
                    params={"state": "open", "per_page": 20})
    return {"repo": repo, "issues": [
        {"number": i["number"], "title": i["title"], "url": i["html_url"], "is_pull_request": "pull_request" in i}
        for i in d.get("items", [])]}


def clean_issue(args: dict) -> dict:
    title = " ".join(str(args.get("title", "")).split())[:250]
    if not title:
        raise IntegrationError("An issue needs a title.")
    return {"repo": _repo(args), "title": title, "body": str(args.get("body") or "")[:50_000]}


async def github_create_issue(user_id: str, args: dict) -> dict:
    a = clean_issue(args)
    d = await _call("POST", f"https://api.github.com/repos/{a['repo']}/issues", name="GitHub",
                    headers={**_bearer(await _token(user_id, "github")), "Accept": "application/vnd.github+json"},
                    json={"title": a["title"], "body": a["body"]})
    return {"url": d.get("html_url"), "number": d.get("number")}
