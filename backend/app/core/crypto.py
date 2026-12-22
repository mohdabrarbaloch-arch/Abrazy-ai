"""Encrypt third-party tokens before they reach the database.

The key is derived from SECRET_KEY, so a leaked database alone does not expose users' Slack,
Notion, GitHub or Gmail tokens. Changing SECRET_KEY makes stored tokens unreadable and users
simply have to connect those apps again.
"""
from __future__ import annotations

import base64

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from app.core.config import settings


def _fernet() -> Fernet:
    key = HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=b"abrazy-integration-tokens-v1").derive(
        settings.SECRET_KEY.encode()
    )
    return Fernet(base64.urlsafe_b64encode(key))


def encrypt(value: str) -> str:
    return _fernet().encrypt(value.encode()).decode()


def decrypt(value: str | None) -> str | None:
    """None when there is nothing stored or it was written with another SECRET_KEY."""
    if not value:
        return None
    try:
        return _fernet().decrypt(value.encode()).decode()
    except InvalidToken:
        return None
