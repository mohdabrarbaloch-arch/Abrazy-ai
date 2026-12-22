"""Stripe billing: checkout session + webhook (gated by BILLING_ENABLED)."""
from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.config import settings
from app.core.db import get_db
from app.models import User

router = APIRouter(prefix="/billing", tags=["billing"])


@router.get("/plans")
async def plans():
    return {
        "plans": [
            {"id": "free", "price": 0, "quota": 100},
            {"id": "pro", "price": 29, "quota": 5000},
            {"id": "team", "price": 99, "quota": 50000},
        ]
    }


@router.post("/checkout")
async def checkout(user: User = Depends(get_current_user)):
    if not settings.BILLING_ENABLED or not settings.STRIPE_SECRET_KEY:
        raise HTTPException(status_code=503, detail="Billing disabled")
    # Phase 2: create a Stripe Checkout Session. Until then, never send a customer to a made-up page.
    raise HTTPException(status_code=501, detail="Payments are not available yet.")


STRIPE_TOLERANCE_SECONDS = 300


def verify_stripe_signature(payload: bytes, header: str, secret: str, now: float | None = None) -> None:
    """Stripe's scheme: header 't=<ts>,v1=<hex>' where v1 = HMAC-SHA256(secret, f'{t}.{payload}'). Audit S14."""
    import hashlib
    import hmac
    import time

    parts: dict[str, list[str]] = {}
    for item in header.split(","):
        k, _, v = item.strip().partition("=")
        parts.setdefault(k, []).append(v)
    try:
        ts = int(parts["t"][0])
    except (KeyError, ValueError, IndexError):
        raise HTTPException(status_code=400, detail="Invalid Stripe signature header")
    if abs((now or time.time()) - ts) > STRIPE_TOLERANCE_SECONDS:
        raise HTTPException(status_code=400, detail="Stripe signature too old")
    expected = hmac.new(secret.encode(), f"{ts}.".encode() + payload, hashlib.sha256).hexdigest()
    if not any(hmac.compare_digest(expected, sig) for sig in parts.get("v1", [])):
        raise HTTPException(status_code=400, detail="Invalid Stripe signature")


@router.post("/webhook")
async def stripe_webhook(request: Request, db: AsyncSession = Depends(get_db)):
    if not settings.STRIPE_WEBHOOK_SECRET:
        raise HTTPException(status_code=503, detail="Webhook secret not configured")
    payload = await request.body()
    verify_stripe_signature(payload, request.headers.get("Stripe-Signature", ""), settings.STRIPE_WEBHOOK_SECRET)
    try:
        event = json.loads(payload)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid JSON")
    if event.get("type") == "checkout.session.completed":
        obj = (event.get("data") or {}).get("object") or {}
        cust = obj.get("client_reference_id")
        if cust:
            user = (await db.execute(select(User).where(User.id == cust))).scalar_one_or_none()
            if user:
                user.stripe_customer_id = obj.get("customer")
                await db.commit()
    return {"received": True}
