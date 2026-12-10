from sqlalchemy import func, select

from app.core.config import settings
from app.models.enums import PlanStatus, PlanType, SubscriptionStatus, VerificationStatus
from app.models.plan import PlanModel
from app.models.subscription import Subscription
from app.models.vehicle import Vehicle


def callable_vehicle(plate: str):
    vehicle_query = select(Vehicle).where(
        Vehicle.plate_number == plate,
        Vehicle.verification_status == VerificationStatus.VERIFIED,
    )
    if settings.app_env == "development" and settings.dev_calls_all_plans:
        return vehicle_query
    latest = (
        select(Subscription.subscription_id)
        .where(Subscription.vehicle_id == Vehicle.vehicle_id)
        .order_by(Subscription.created_at.desc(), Subscription.subscription_id.desc())
        .limit(1)
        .correlate(Vehicle)
        .scalar_subquery()
    )
    return (
        vehicle_query
        .join(Subscription, Subscription.subscription_id == latest)
        .join(PlanModel, PlanModel.plan_id == Subscription.plan_id)
        .where(
            Subscription.user_id == Vehicle.owner_id,
            Subscription.status == SubscriptionStatus.ACTIVE,
            Subscription.expires_at.is_(None) | (Subscription.expires_at > func.now()),
            PlanModel.status == PlanStatus.ACTIVE,
            PlanModel.plan_type.in_([PlanType.MASKED, PlanType.PREMIUM]),
        )
    )
