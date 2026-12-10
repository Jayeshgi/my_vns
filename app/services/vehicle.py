import logging
from uuid import UUID

from sqlalchemy import select, true
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.catalog import CATALOG
from app.models.enums import PlanStatus, SubscriptionStatus
from app.models.plan import PlanModel
from app.models.subscription import Subscription
from app.models.user import User
from app.models.vehicle import Vehicle
from app.schemas.vehicle import VehicleCreate, clean_plate
from app.services.eligibility import effective_subscription
from app.services.exceptions import (
    PlanInactive,
    PlanNotFound,
    PriceChanged,
    ProfileIncomplete,
    VehicleAlreadyExists,
    VehicleNotFound,
)

logger = logging.getLogger(__name__)


def _vehicle_response(
    vehicle: Vehicle,
    plan_id: str | None,
    subscription_status: SubscriptionStatus | str | None,
    subscription_id: UUID | None = None,
) -> dict[str, object]:
    response = {
        "vehicle_id": vehicle.vehicle_id,
        "verification_status": vehicle.verification_status.value,
        "effective_plan_id": plan_id
        if subscription_status == SubscriptionStatus.ACTIVE
        else None,
        "share_contact": vehicle.share_contact,
        "plate_number": vehicle.plate_number,
        "brand_name": vehicle.brand_name,
        "model_name": vehicle.model_name,
        "created_at": vehicle.created_at,
        "subscription_id": subscription_id,
        "plan_id": plan_id,
        "subscription_status": (
            SubscriptionStatus(subscription_status)
            if subscription_status is not None
            and not isinstance(subscription_status, SubscriptionStatus)
            else subscription_status
        ),
    }
    return response


async def register_vehicle(
    db: AsyncSession,
    user: User,
    body: VehicleCreate,
) -> dict[str, object]:
    if not user.is_profile_complete:
        logger.warning("Register vehicle failed")
        raise ProfileIncomplete

    plan = await db.get(PlanModel, body.plan_id, with_for_update=True)
    if plan is None:
        raise PlanNotFound
    if PlanStatus(plan.status) != PlanStatus.ACTIVE:
        raise PlanInactive
    if plan.price != body.reviewed_price:
        raise PriceChanged

    existing = await db.scalar(
        select(Vehicle).where(Vehicle.plate_number == body.plate_number)
    )
    if existing:
        logger.warning("Register vehicle failed")
        raise VehicleAlreadyExists

    vehicle = Vehicle(
        owner_id=user.user_id,
        plate_number=body.plate_number,
        brand_name=body.brand_name,
        model_name=body.model_name,
        catalog_source="catalog"
        if body.model_name in CATALOG.get(body.brand_name, ())
        else "custom",
    )
    db.add(vehicle)
    subscription_status = (
        SubscriptionStatus.ACTIVE if plan.price == 0 else SubscriptionStatus.PENDING
    )
    try:
        await db.flush()
        subscription = Subscription(
            user_id=user.user_id,
            vehicle_id=vehicle.vehicle_id,
            plan_id=plan.plan_id,
            agreed_price=plan.price,
            status=subscription_status,
        )
        db.add(subscription)
        await db.flush()
        subscription_id = subscription.subscription_id
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        existing = await db.scalar(
            select(Vehicle.vehicle_id).where(Vehicle.plate_number == body.plate_number)
        )
        if existing is not None:
            logger.warning("Register vehicle failed")
            raise VehicleAlreadyExists from exc
        raise

    await db.refresh(vehicle)
    return _vehicle_response(
        vehicle,
        plan.plan_id,
        subscription_status,
        subscription_id,
    )


async def list_vehicles(
    db: AsyncSession,
    owner_id: UUID,
) -> list[dict[str, object]]:
    latest = (
        select(Subscription.plan_id, Subscription.status, Subscription.subscription_id)
        .where(Subscription.vehicle_id == Vehicle.vehicle_id)
        .order_by(Subscription.created_at.desc(), Subscription.subscription_id.desc())
        .limit(1)
        .lateral()
    )
    effective_plan = (
        effective_subscription(Vehicle.vehicle_id)
        .with_only_columns(Subscription.plan_id)
        .scalar_subquery()
    )
    rows = await db.execute(
        select(
            Vehicle,
            latest.c.plan_id,
            latest.c.status,
            latest.c.subscription_id,
            effective_plan,
        )
        .outerjoin(latest, true())
        .where(Vehicle.owner_id == owner_id)
        .order_by(Vehicle.plate_number)
    )
    return [
        dict(
            _vehicle_response(vehicle, plan, status, sub_id),
            effective_plan_id=current_plan,
        )
        for vehicle, plan, status, sub_id, current_plan in rows
    ]


async def get_by_number(
    db: AsyncSession,
    plate_number: str,
    owner_id: UUID,
) -> dict[str, object]:
    row = (
        await db.execute(
            select(Vehicle, Subscription)
            .outerjoin(Subscription, Subscription.vehicle_id == Vehicle.vehicle_id)
            .where(
                Vehicle.plate_number == clean_plate(plate_number),
                Vehicle.owner_id == owner_id,
            )
            .order_by(
                Subscription.created_at.desc(), Subscription.subscription_id.desc()
            )
            .limit(1)
        )
    ).first()
    if row is None:
        raise VehicleNotFound
    vehicle, subscription = row
    if subscription is None:
        return _vehicle_response(vehicle, None, None)
    response = _vehicle_response(
        vehicle, subscription.plan_id, subscription.status, subscription.subscription_id
    )
    current = await db.scalar(effective_subscription(vehicle.vehicle_id))
    plan = await db.get(PlanModel, subscription.plan_id)
    response.update(
        plan_name=plan.plan_name,
        plan_price=subscription.agreed_price
        if subscription.agreed_price is not None
        else plan.price,
        expires_at=subscription.expires_at,
    )
    response["effective_plan_id"] = current.plan_id if current else None
    return response


async def delete_vehicle(
    db: AsyncSession,
    vehicle_id: UUID,
    owner_id: UUID,
) -> None:
    vehicle = await db.scalar(
        select(Vehicle).where(
            Vehicle.vehicle_id == vehicle_id,
            Vehicle.owner_id == owner_id,
        )
    )
    if vehicle is None:
        raise VehicleNotFound

    await db.delete(vehicle)
    await db.commit()
