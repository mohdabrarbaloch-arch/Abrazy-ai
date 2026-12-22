"""Auth dependencies + rate limiting middleware."""
from __future__ import annotations

import logging
import time
from collections import defaultdict, deque
from datetime import datetime, timezone

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.security import decode_token
from app.core.config import settings
from app.models import User

bearer = HTTPBearer(auto_error=False)


async def get_current_user(
    request: Request,
    creds: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: AsyncSession = Depends(get_db),
) -> User:
    if creds is None:
        # Allow API-key auth via header "X-API-Key"
        api_key = request.headers.get("X-API-Key")
        if api_key:
            from app.models import ApiKey
            from app.core.security import verify_api_key

            # Look up by the stored prefix (S20) instead of hashing against every key in the table.
            prefix = api_key.removeprefix("ak_")[:8]
            rows = (await db.execute(select(ApiKey).where(ApiKey.prefix == prefix))).scalars().all()
            for k in rows:
                if verify_api_key(api_key, k.key_hash):
                    user = await db.get(User, k.user_id)
                    if user and user.is_active:
                        k.last_used_at = datetime.now(timezone.utc)
                        await db.commit()
                        return user
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated")
    try:
        payload = decode_token(creds.credentials)
    except Exception:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token")
    if payload.get("type") != "access":
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Wrong token type")
    user = (await db.execute(select(User).where(User.id == payload["sub"]))).scalar_one_or_none()
    if not user or not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User inactive")
    return user


async def get_optional_user(
    request: Request,
    creds: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: AsyncSession = Depends(get_db),
) -> User | None:
    """Return the logged-in user, or None for anonymous visitors.

    Never substitute another account: an anonymous request must not act as any user.
    Use this only on routes that serve public data; private data uses get_current_user.
    """
    try:
        return await get_current_user(request, creds, db)
    except HTTPException:
        return None


# --- Rate limiter (audit F2-F4) ---------------------------------------------------------------
# Keyed by user id when a valid access token is present, else by the real client IP.
# Uses Redis (shared by all API instances) when reachable, otherwise an in-process window
# that evicts idle keys. The middleware turns a hit into a proper 429 response.

log = logging.getLogger("ratelimit")


def client_ip(request) -> str:
    headers = getattr(request, "headers", None) or {}
    if settings.TRUST_PROXY_HEADERS:
        # A header the edge always overwrites (Render sits behind Cloudflare: CF-Connecting-IP).
        if settings.CLIENT_IP_HEADER:
            ip = headers.get(settings.CLIENT_IP_HEADER.lower(), "").strip()
            if ip:
                return ip
        # Proxies append to X-Forwarded-For, so everything left of the last entry can be forged
        # by the client. Only the last entry was written by our own proxy.
        fwd = [x.strip() for x in headers.get("x-forwarded-for", "").split(",") if x.strip()]
        if fwd:
            return fwd[-1]
    client = getattr(request, "client", None)
    return client.host if client else "anon"


def rate_key(request) -> str:
    headers = getattr(request, "headers", None) or {}
    auth = headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        try:
            payload = decode_token(auth[7:])
            if payload.get("type") == "access" and payload.get("sub"):
                return f"u:{payload['sub']}"
        except Exception:
            pass
    return f"ip:{client_ip(request)}"


class RateLimiter:
    def __init__(self, per_minute: int, redis_url: str | None = None) -> None:
        self.per_minute = per_minute
        self.hits: dict[str, deque] = defaultdict(deque)
        self._last_sweep = time.time()
        self._redis_url = redis_url
        self._redis = None
        self._redis_checked_at = 0.0

    async def _redis_client(self):
        if not self._redis_url:
            return None
        now = time.time()
        if self._redis is None and now - self._redis_checked_at > 60:
            self._redis_checked_at = now
            try:
                import redis.asyncio as aioredis

                client = aioredis.from_url(self._redis_url, socket_connect_timeout=0.5, socket_timeout=0.5)
                await client.ping()
                self._redis = client
            except Exception:  # noqa: BLE001
                self._redis = None
        return self._redis

    def _hit_memory(self, key: str, now: float) -> int | None:
        if now - self._last_sweep > 60:  # drop keys idle for a minute so memory cannot grow forever
            for k in [k for k, w in self.hits.items() if not w or w[-1] < now - 60]:
                del self.hits[k]
            self._last_sweep = now
        window = self.hits[key]
        while window and window[0] < now - 60:
            window.popleft()
        if len(window) >= self.per_minute:
            return max(1, int(60 - (now - window[0])))
        window.append(now)
        return None

    async def hit(self, request) -> int | None:
        """Record a request. Returns seconds to wait when over the limit, else None."""
        key = rate_key(request)
        now = time.time()
        r = await self._redis_client()
        if r is not None:
            try:
                bucket = f"rl:{key}:{int(now // 60)}"
                count = await r.incr(bucket)
                if count == 1:
                    await r.expire(bucket, 61)
                return None if count <= self.per_minute else max(1, 60 - int(now % 60))
            except Exception as e:  # noqa: BLE001
                log.warning("Redis rate limit failed, using memory: %s", e)
                self._redis = None
        return self._hit_memory(key, now)

    async def __call__(self, request) -> None:
        if await self.hit(request) is not None:
            raise HTTPException(status_code=429, detail="Rate limit exceeded")


rate_limiter = RateLimiter(
    settings.RATE_LIMIT_PER_MINUTE,
    redis_url=None if settings.ENVIRONMENT == "test" else settings.REDIS_URL,
)
