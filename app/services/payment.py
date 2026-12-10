import logging
from datetime import datetime, timezone
from uuid import UUID, uuid5

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.enums import (
    PaymentProviderName,
    PaymentStatus,
    SubscriptionStatus,
)
from app.models.payment import Payment
from app.models.plan import PlanModel
from app.models.subscription import Subscription
from app.providers.base import PaymentProvider
from app.services.exceptions import SubscriptionNotFound, SubscriptionNotPayable

logger = logging.getLogger(__name__)


async def create_payment_link(
    db: AsyncSession,
    subscription_id: UUID,
    provider: PaymentProvider,
    owner_id: UUID,
) -> tuple[Payment, str]:
    subscription = await db.get(Subscription, subscription_id, with_for_update=True)
    if subscription is None or subscription.user_id != owner_id:
        logger.warning(
            "Create payment link failed: subscription %s not found", subscription_id
        )
        raise SubscriptionNotFound

    if SubscriptionStatus(subscription.status) != SubscriptionStatus.PENDING:
        logger.warning(
            "Create payment link failed: subscription %s is not payable",
            subscription_id,
        )
        raise SubscriptionNotPayable

    provider_name = PaymentProviderName(settings.payment_provider.upper())
    existing = await db.scalar(
        select(Payment)
        .where(
            Payment.subscription_id == subscription_id,
            Payment.provider == provider_name,
            Payment.status == PaymentStatus.CREATED,
        )
        .order_by(Payment.created_at.desc())
        .limit(1)
    )
    if existing:
        if existing.expires_at is None or existing.expires_at > datetime.now(
            timezone.utc
        ):
            return existing, subscription.plan_id
        existing.status = PaymentStatus.EXPIRED

    plan = await db.get(PlanModel, subscription.plan_id)
    if plan is None:
        logger.warning(
            "Create payment link failed: plan %s for subscription %s not found",
            subscription.plan_id,
            subscription_id,
        )
        raise SubscriptionNotPayable

    amount = (
        subscription.agreed_price
        if subscription.agreed_price is not None
        else plan.price
    )
    if amount <= 0:
        logger.warning(
            "Create payment link failed: subscription %s has a non-payable amount",
            subscription_id,
        )
        raise SubscriptionNotPayable

    attempts = await db.scalar(
        select(func.count())
        .select_from(Payment)
        .where(
            Payment.subscription_id == subscription_id,
            Payment.provider == provider_name,
        )
    )
    reference = uuid5(subscription_id, f"{provider_name.value}:{attempts}").hex
    try:
        link = await provider.create_payment_link(
            subscription_id=subscription_id,
            amount=amount,
            description=plan.plan_name,
            reference=reference,
        )
    except (OSError, ValueError, KeyError) as exc:
        raise HTTPException(503, "Payment provider unavailable") from exc
    payment = Payment(
        subscription_id=subscription_id,
        provider=provider_name,
        provider_link_id=link.provider_link_id,
        amount=amount,
        status=PaymentStatus.CREATED,
        payment_url=link.payment_url,
        expires_at=link.expires_at,
    )
    db.add(payment)
    await db.flush()
    await db.commit()
    await db.refresh(payment)
    return payment, subscription.plan_id


async def settle_link(db, link_id, currency, minor_amount, state):
    query = select(Payment).where(
        Payment.provider == PaymentProviderName.RAZORPAY,
        Payment.provider_link_id == link_id,
    )
    subscription_id = await db.scalar(query.with_only_columns(Payment.subscription_id))
    if subscription_id is None:
        raise HTTPException(404, "Unknown checkout")
    sub = await db.get(Subscription, subscription_id, with_for_update=True)
    payment = await db.scalar(query.with_for_update())
    if currency != payment.currency or minor_amount != int(payment.amount * 100):
        raise HTTPException(409, "Checkout amount or currency mismatch")
    if payment.status == PaymentStatus.PAID:
        return
    if state == "paid":
        if sub.status == SubscriptionStatus.CANCELLED or sub.vehicle_id is None:
            raise HTTPException(409, "Subscription unavailable")
        payment.status = PaymentStatus.PAID
        sub.status = SubscriptionStatus.ACTIVE
    else:
        payment.status = (
            PaymentStatus.EXPIRED if state == "expired" else PaymentStatus.CANCELLED
        )
    await db.commit()
