"""Security helpers: password hashing, JWT, API keys."""
from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt

from app.core.config import settings


# --- Passwords (bcrypt direct; passlib dropped for version stability) ---
def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


get_password_hash = hash_password


def verify_password(plain: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(plain.encode("utf-8"), hashed.encode("utf-8"))
    except ValueError:
        return False


# --- JWT ---
def create_access_token(subject: str, expires_delta: timedelta | None = None, version: int = 0) -> str:
    now = datetime.now(timezone.utc)
    expire = now + (expires_delta if expires_delta is not None else timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES))
    payload = {
        "sub": subject,
        "type": "access",
        "ver": version,
        "iat": now,
        "exp": expire,
    }
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def create_refresh_token(subject: str, version: int = 0) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": subject,
        "type": "refresh",
        "ver": version,
        "iat": now,
        "exp": now + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS),
    }
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def decode_token(token: str) -> dict:
    return jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.JWT_ALGORITHM])


# --- Short-lived signed values (OAuth state) ---
def create_signed_value(purpose: str, data: dict, minutes: int = 10) -> str:
    now = datetime.now(timezone.utc)
    payload = {**data, "type": purpose, "nonce": secrets.token_urlsafe(16), "iat": now,
               "exp": now + timedelta(minutes=minutes)}
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def read_signed_value(token: str, purpose: str) -> dict:
    """Decode and check purpose; raises ValueError when invalid or expired."""
    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.JWT_ALGORITHM])
    except jwt.PyJWTError as e:
        raise ValueError("invalid signed value") from e
    if payload.get("type") != purpose:
        raise ValueError("wrong purpose")
    return payload


# --- Single-use random secrets (magic links, login codes): store only the hash ---
def new_secret_token() -> tuple[str, str]:
    raw = secrets.token_urlsafe(32)
    return raw, hashlib.sha256(raw.encode()).hexdigest()


def hash_secret_token(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


# --- API keys (public prefix + sha256 secret) ---
def generate_api_key() -> tuple[str, str]:
    """Returns (prefix, full_key). Store only the hash of full_key."""
    raw = secrets.token_urlsafe(32)
    prefix = raw[:8]
    return prefix, f"ak_{raw}"


def hash_api_key(full_key: str) -> str:
    return hashlib.sha256(full_key.encode()).hexdigest()


def verify_api_key(full_key: str, stored_hash: str) -> bool:
    return secrets.compare_digest(hash_api_key(full_key), stored_hash)
