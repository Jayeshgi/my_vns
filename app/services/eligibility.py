from sqlalchemy import func, or_, select

from app.models.enums import SubscriptionStatus
from app.models.subscription import Subscription


def effective_subscription(vehicle_id):
    return (
        select(Subscription)
        .where(
            Subscription.vehicle_id == vehicle_id,
            Subscription.status == SubscriptionStatus.ACTIVE,
            or_(
                Subscription.expires_at.is_(None), Subscription.expires_at > func.now()
            ),
        )
        .order_by(Subscription.created_at.desc(), Subscription.subscription_id.desc())
        .limit(1)
    )
