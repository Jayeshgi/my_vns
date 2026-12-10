"""Razorpay authenticates this endpoint with an HMAC over the original body."""

import hashlib
import hmac
import json

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.db.session import get_db
from app.services.payment import settle_link

router = APIRouter(prefix="/payments", tags=["payments"])


@router.post("/webhook", status_code=204)
async def webhook(request: Request, db: AsyncSession = Depends(get_db)):
    secret = settings.razorpay_webhook_secret
    if settings.payment_provider != "razorpay" or not secret:
        raise HTTPException(403, "Provider callback disabled")
    raw = bytearray()
    async for chunk in request.stream():
        if len(raw) + len(chunk) > 512_000:
            raise HTTPException(413, "Event too large")
        raw.extend(chunk)
    expected = hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(
        expected.encode(), request.headers.get("x-razorpay-signature", "").encode()
    ):
        raise HTTPException(401, "Invalid signature")
    try:
        event = json.loads(raw)
        kind = event["event"]
        states = {
            "payment_link.paid": "paid",
            "payment_link.expired": "expired",
            "payment_link.cancelled": "cancelled",
        }
        if kind not in states:
            return
        entity = event["payload"]["payment_link"]["entity"]
        if entity["status"] != states[kind]:
            raise ValueError
        if kind == "payment_link.paid" and entity["amount_paid"] != entity["amount"]:
            raise ValueError
        await settle_link(
            db, entity["id"], entity["currency"], entity["amount"], states[kind]
        )
    except (ValueError, TypeError, KeyError) as exc:
        raise HTTPException(400, "Invalid payment event") from exc
