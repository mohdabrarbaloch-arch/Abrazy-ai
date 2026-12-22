"""Auth routes: register, login, refresh, me, OAuth, magic links.

Security notes (Phase 0 audit, Dec 2026):
- Emails are compared lower-cased; login never creates accounts (S7).
- Magic links and OAuth login codes are random, single-use, stored hashed, never
  returned by the API except in local development with MAGIC_LINK_DEBUG (S8, S9).
- OAuth state is signed by the server and echoed back to the browser, which checks it
  against the value it stored before leaving for the provider (S10).
- Only provider-verified emails can sign in or link to an existing account (S11).
- Google sign-in sends Google's access token to the backend, which checks it with Google;
  the old derived password "google_<id>" is refused (S21).
"""
from __future__ import annotations

import asyncio
import logging
import re
import secrets
import urllib.parse
from datetime import datetime, timedelta, timezone

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import client_ip, get_current_user, login_limiter
from app.core.config import is_local_env, settings
from app.core.db import get_db
from app.core.security import (
    create_access_token,
    create_refresh_token,
    create_signed_value,
    decode_token,
    hash_password,
    hash_secret_token,
    new_secret_token,
    read_signed_value,
    verify_password,
)
from app.models import ApiKey, AuthToken, Integration, User
from app.schemas import LoginIn, RefreshIn, TokenPair, UserCreate, UserOut

log = logging.getLogger("auth")
router = APIRouter(prefix="/auth", tags=["auth"])

MAGIC_LINK_MINUTES = 15
LOGIN_CODE_MINUTES = 2
_DUMMY_HASH = hash_password("timing-equaliser")
# Passwords the old frontend derived from a Google account id. Never accept them again.
_LEGACY_GOOGLE_PASSWORD = re.compile(r"^google_\d+$")


# --- helpers ---------------------------------------------------------------------------------------

def _norm(email: str) -> str:
    return email.strip().lower()


async def _user_by_email(db: AsyncSession, email: str) -> User | None:
    return (await db.execute(select(User).where(func.lower(User.email) == _norm(email)))).scalar_one_or_none()


def _token_pair(user: User) -> TokenPair:
    return TokenPair(access_token=create_access_token(user.id, version=user.token_version),
                     refresh_token=create_refresh_token(user.id, version=user.token_version))


async def _throttle(request: Request, email: str) -> None:
    """Slow down password guessing against one account from one address."""
    if login_limiter.hit_key(f"login:{_norm(email)}:{client_ip(request)}") is not None:
        raise HTTPException(status_code=429, detail="Too many attempts. Please wait a minute and try again.")


async def _issue_single_use(db: AsyncSession, purpose: str, minutes: int, *, email: str | None = None,
                            user_id: str | None = None) -> str:
    raw, digest = new_secret_token()
    db.add(AuthToken(
        purpose=purpose, token_hash=digest, email=email, user_id=user_id,
        expires_at=datetime.now(timezone.utc) + timedelta(minutes=minutes),
    ))
    await db.commit()
    return raw


async def _consume_single_use(db: AsyncSession, purpose: str, raw: str) -> AuthToken:
    row = (
        await db.execute(select(AuthToken).where(AuthToken.token_hash == hash_secret_token(raw),
                                                 AuthToken.purpose == purpose))
    ).scalar_one_or_none()
    now = datetime.now(timezone.utc)
    if row is None or row.used_at is not None:
        raise HTTPException(status_code=401, detail="Invalid or already used link")
    expires = row.expires_at if row.expires_at.tzinfo else row.expires_at.replace(tzinfo=timezone.utc)
    if expires < now:
        raise HTTPException(status_code=401, detail="Link expired")
    row.used_at = now
    await db.commit()
    return row


async def _find_or_create_verified(db: AsyncSession, email: str, full_name: str, provider: str) -> User:
    """Called only with an email the provider has verified."""
    user = await _user_by_email(db, email)
    if user is None:
        user = User(
            email=_norm(email),
            hashed_password=hash_password(secrets.token_urlsafe(32)),
            full_name=(full_name or email.split("@")[0])[:255],
            user_metadata={"oauth_provider": provider, "registered_at": datetime.now(timezone.utc).isoformat()},
            email_verified=True,
        )
        db.add(user)
        await db.commit()
        await db.refresh(user)
    if not user.is_active:
        raise HTTPException(status_code=403, detail="Account disabled")
    if not user.email_verified:
        # The account was made with a password by someone who never proved they own this address.
        # The owner has just arrived, so nothing set up before now may keep access: not the
        # password, not old sessions, not API keys or connected apps.
        user.email_verified = True
        user.hashed_password = hash_password(secrets.token_urlsafe(32))
        user.token_version += 1
        await db.execute(delete(ApiKey).where(ApiKey.user_id == user.id))
        await db.execute(delete(Integration).where(Integration.user_id == user.id))
        await db.commit()
        await db.refresh(user)
    return user


# --- email + password --------------------------------------------------------------------------------

@router.post("/register", response_model=UserOut, status_code=status.HTTP_201_CREATED)
async def register(body: UserCreate, db: AsyncSession = Depends(get_db)):
    if await _user_by_email(db, body.email):
        raise HTTPException(status_code=409, detail="Email already registered. Please Sign In.")
    if _LEGACY_GOOGLE_PASSWORD.match(body.password):
        raise HTTPException(status_code=422, detail="Please choose a different password")
    user = User(
        email=_norm(body.email),
        hashed_password=hash_password(body.password),
        full_name=(body.full_name or body.email.split("@")[0].capitalize())[:255],
        user_metadata={"registered_at": datetime.now(timezone.utc).isoformat()},
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)
    return user


@router.post("/login", response_model=TokenPair)
async def login(body: LoginIn, request: Request, db: AsyncSession = Depends(get_db)):
    await _throttle(request, body.email)
    user = await _user_by_email(db, body.email)
    # Same message whether the email exists or not, so the endpoint cannot list accounts.
    bad = HTTPException(status_code=401, detail="Incorrect email or password")
    if user is None:
        await asyncio.to_thread(verify_password, body.password, _DUMMY_HASH)  # similar response time
        raise bad
    if _LEGACY_GOOGLE_PASSWORD.match(body.password):
        raise HTTPException(status_code=401, detail="This account uses Google sign-in. Please use 'Continue with Google'.")
    if not await asyncio.to_thread(verify_password, body.password, user.hashed_password):
        raise bad
    if not user.is_active:
        raise HTTPException(status_code=403, detail="Account disabled")
    return _token_pair(user)


@router.post("/refresh", response_model=TokenPair)
async def refresh(body: RefreshIn, db: AsyncSession = Depends(get_db)):
    try:
        payload = decode_token(body.refresh_token)
    except Exception:
        raise HTTPException(status_code=401, detail="Invalid refresh token")
    if payload.get("type") != "refresh":
        raise HTTPException(status_code=401, detail="Not a refresh token")
    user = await db.get(User, payload.get("sub"))
    if user is None or not user.is_active or payload.get("ver", 0) != user.token_version:
        raise HTTPException(status_code=401, detail="User not found or inactive")
    return _token_pair(user)


@router.post("/logout-all", status_code=204, response_model=None)
async def logout_all(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)) -> None:
    """End every session on every device, including this one."""
    user.token_version += 1
    await db.commit()


@router.get("/me", response_model=UserOut)
async def me(user: User = Depends(get_current_user)):
    return user


@router.patch("/profile", response_model=UserOut)
async def update_profile(body: dict, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """Update user profile — merges body into user_metadata."""
    import copy
    import json

    from sqlalchemy.orm.attributes import flag_modified

    if len(json.dumps(body, default=str)) > 20_000:
        raise HTTPException(status_code=413, detail="Profile data too large")
    current_meta = copy.deepcopy(user.user_metadata or {})
    current_meta.update(body["user_metadata"] if isinstance(body.get("user_metadata"), dict) else body)
    current_meta["updated_at"] = datetime.now(timezone.utc).isoformat()
    user.user_metadata = current_meta
    if isinstance(body.get("full_name"), str) and body["full_name"].strip():
        user.full_name = body["full_name"].strip()[:255]
    flag_modified(user, "user_metadata")
    await db.commit()
    await db.refresh(user)
    return user


# --- Google sign-in from the browser (implicit flow access token) ---------------------------------

class GoogleTokenIn(BaseModel):
    access_token: str = Field(min_length=10, max_length=4096)


@router.post("/google/token", response_model=TokenPair)
async def google_token_login(body: GoogleTokenIn, db: AsyncSession = Depends(get_db)):
    """Exchange a Google access token (from @react-oauth/google) for Abrazy tokens.

    Google is asked who the token belongs to and which app it was issued to. A token
    issued to another app is refused, so a site cannot replay its users' tokens here.
    """
    if not settings.GOOGLE_CLIENT_ID:
        raise HTTPException(status_code=501, detail="Google sign-in is not configured")
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            info = await client.get("https://oauth2.googleapis.com/tokeninfo",
                                    params={"access_token": body.access_token})
    except httpx.HTTPError:
        raise HTTPException(status_code=502, detail="Could not reach Google")
    if info.status_code != 200:
        raise HTTPException(status_code=401, detail="Invalid Google token")
    data = info.json()
    if data.get("aud") != settings.GOOGLE_CLIENT_ID and data.get("azp") != settings.GOOGLE_CLIENT_ID:
        raise HTTPException(status_code=401, detail="Google token was issued to a different app")
    email = data.get("email")
    if not email or str(data.get("email_verified")).lower() != "true":
        raise HTTPException(status_code=401, detail="Google account email is not verified")
    user = await _find_or_create_verified(db, email, email.split("@")[0], "google")
    return _token_pair(user)


# --- Redirect OAuth (GitHub, Google server flow) ----------------------------------------------------

_PROVIDERS = {
    "google": {
        "auth_url": "https://accounts.google.com/o/oauth2/v2/auth",
        "scope": "openid email profile",
        "id": lambda: settings.GOOGLE_CLIENT_ID,
    },
    "github": {
        "auth_url": "https://github.com/login/oauth/authorize",
        "scope": "read:user user:email",
        "id": lambda: settings.GITHUB_CLIENT_ID,
    },
}


def _callback_url(provider: str) -> str:
    return f"{settings.BACKEND_URL}/api/auth/oauth/{provider}/callback"


def _frontend_error(code: str) -> RedirectResponse:
    return RedirectResponse(url=f"{settings.FRONTEND_URL}/auth/callback?error={code}")


@router.get("/oauth/{provider}/connect")
async def oauth_connect(provider: str):
    """Start OAuth. The browser must keep `state` (sessionStorage) and compare it on return."""
    p = _PROVIDERS.get(provider.lower())
    if p is None:
        raise HTTPException(status_code=400, detail=f"Provider '{provider}' not supported")
    client_id = p["id"]()
    if not client_id or client_id.startswith("YOUR_"):
        raise HTTPException(status_code=501, detail=f"{provider} sign-in is not configured")
    state = create_signed_value("oauth_state", {"provider": provider.lower()}, minutes=10)
    params = {
        "client_id": client_id,
        "redirect_uri": _callback_url(provider.lower()),
        "scope": p["scope"],
        "state": state,
        "response_type": "code",
    }
    return {"url": f"{p['auth_url']}?{urllib.parse.urlencode(params)}", "state": state}


async def _google_profile(client: httpx.AsyncClient, code: str) -> tuple[str, str]:
    tok = await client.post("https://oauth2.googleapis.com/token", data={
        "code": code,
        "client_id": settings.GOOGLE_CLIENT_ID,
        "client_secret": settings.GOOGLE_CLIENT_SECRET,
        "redirect_uri": _callback_url("google"),
        "grant_type": "authorization_code",
    })
    tok.raise_for_status()
    info = (await client.get("https://www.googleapis.com/oauth2/v3/userinfo",
                             headers={"Authorization": f"Bearer {tok.json()['access_token']}"})).json()
    if not info.get("email") or not info.get("email_verified"):
        raise ValueError("email not verified")
    return info["email"], info.get("name") or info["email"].split("@")[0]


async def _github_profile(client: httpx.AsyncClient, code: str) -> tuple[str, str]:
    tok = await client.post("https://github.com/login/oauth/access_token", headers={"Accept": "application/json"}, data={
        "client_id": settings.GITHUB_CLIENT_ID,
        "client_secret": settings.GITHUB_CLIENT_SECRET,
        "code": code,
        "redirect_uri": _callback_url("github"),
    })
    tok.raise_for_status()
    auth = {"Authorization": f"Bearer {tok.json()['access_token']}", "Accept": "application/json"}
    profile = (await client.get("https://api.github.com/user", headers=auth)).json()
    emails = (await client.get("https://api.github.com/user/emails", headers=auth)).json()
    primary = next((e["email"] for e in emails if e.get("primary") and e.get("verified")), None)
    if not primary:
        raise ValueError("no verified primary email")
    return primary, profile.get("name") or profile.get("login") or primary.split("@")[0]


@router.get("/oauth/{provider}/callback")
async def oauth_callback(
    provider: str,
    code: str = Query(..., max_length=2048),
    state: str = Query(..., max_length=4096),
    db: AsyncSession = Depends(get_db),
):
    """Provider redirects here. We redirect the browser on with a one-time login code (no tokens in URLs)."""
    provider = provider.lower()
    if provider not in _PROVIDERS:
        raise HTTPException(status_code=400, detail=f"Provider '{provider}' not supported")
    try:
        if read_signed_value(state, "oauth_state").get("provider") != provider:
            return _frontend_error("invalid_state")
    except ValueError:
        return _frontend_error("invalid_state")

    try:
        async with httpx.AsyncClient(timeout=10) as client:
            email, full_name = await (_google_profile if provider == "google" else _github_profile)(client, code)
    except Exception as e:  # noqa: BLE001
        log.warning("OAuth exchange failed for %s: %s", provider, e)
        return _frontend_error(f"{provider}_exchange_failed")

    user = await _find_or_create_verified(db, email, full_name, provider)
    login_code = await _issue_single_use(db, "login_code", LOGIN_CODE_MINUTES, user_id=user.id)
    query = urllib.parse.urlencode({"login_code": login_code, "state": state})
    return RedirectResponse(url=f"{settings.FRONTEND_URL}/auth/callback?{query}")


class LoginCodeIn(BaseModel):
    login_code: str = Field(min_length=10, max_length=256)


@router.post("/oauth/exchange", response_model=TokenPair)
async def exchange_login_code(body: LoginCodeIn, db: AsyncSession = Depends(get_db)):
    row = await _consume_single_use(db, "login_code", body.login_code)
    user = await db.get(User, row.user_id)
    if user is None or not user.is_active:
        raise HTTPException(status_code=401, detail="User not found or inactive")
    return _token_pair(user)


# --- Magic link ----------------------------------------------------------------------------------

class MagicLinkIn(BaseModel):
    email: EmailStr


class MagicVerifyIn(BaseModel):
    token: str = Field(min_length=10, max_length=256)


async def _send_email(to: str, subject: str, html: str) -> None:
    async with httpx.AsyncClient(timeout=10) as client:
        r = await client.post(
            "https://api.resend.com/emails",
            headers={"Authorization": f"Bearer {settings.RESEND_API_KEY}"},
            json={"from": settings.EMAIL_FROM, "to": [to], "subject": subject, "html": html},
        )
        r.raise_for_status()


@router.post("/magic-link")
async def send_magic_link(body: MagicLinkIn, request: Request, db: AsyncSession = Depends(get_db)):
    """Email a single-use sign-in link. The account is created only when the link is used."""
    await _throttle(request, body.email)
    debug = settings.MAGIC_LINK_DEBUG and is_local_env(settings)
    if not settings.RESEND_API_KEY and not debug:
        raise HTTPException(status_code=503, detail="Email sign-in is not available right now")

    email = _norm(body.email)
    raw = await _issue_single_use(db, "magic_link", MAGIC_LINK_MINUTES, email=email)
    link = f"{settings.FRONTEND_URL}/auth/verify?token={raw}"
    response: dict = {"message": "If that address can receive email, a sign-in link is on its way."}
    if debug:
        response["dev_link"] = link
        return response
    try:
        await _send_email(email, "Your Abrazy AI sign-in link",
                          f'<p>Click to sign in (valid {MAGIC_LINK_MINUTES} minutes, one use):</p>'
                          f'<p><a href="{link}">Sign in to Abrazy AI</a></p>')
    except httpx.HTTPError as e:
        log.warning("Magic link email failed: %s", e)
        raise HTTPException(status_code=502, detail="Could not send the email, please try again")
    return response


@router.post("/magic-link/verify", response_model=TokenPair)
async def verify_magic_link(body: MagicVerifyIn, db: AsyncSession = Depends(get_db)):
    """POST (not GET) so email link scanners that prefetch URLs cannot use up the link."""
    row = await _consume_single_use(db, "magic_link", body.token)
    user = await _find_or_create_verified(db, row.email or "", (row.email or "").split("@")[0], "magic_link")
    return _token_pair(user)
