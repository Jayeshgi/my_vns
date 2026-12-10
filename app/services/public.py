import logging
from contextlib import suppress

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import LookupResult, PlanType, VerificationStatus
from app.models.lookup import Lookup
from app.models.plan import PlanModel
from app.models.user import User
from app.models.vehicle import Vehicle
from app.schemas.vehicle import clean_plate
from app.services.calling import callable_vehicle
from app.services.eligibility import effective_subscription
from app.services.exceptions import VehicleNotFound

logger = logging.getLogger(__name__)


async def record_lookup(
    db: AsyncSession,
    plate_number: str,
    result: LookupResult,
    ip: str | None,
) -> None:
    db.add(
        Lookup(
            plate_number=plate_number,
            result=result.value,
            ip=ip,
        )
    )
    try:
        await db.commit()
    except SQLAlchemyError:
        logger.warning("Lookup audit write failed")
        with suppress(SQLAlchemyError):
            await db.rollback()


async def lookup_vehicle(
    db: AsyncSession,
    plate_number: str,
    ip: str | None,
) -> dict:
    plate = clean_plate(plate_number)
    row = (
        await db.execute(
            select(Vehicle, User)
            .join(User, User.user_id == Vehicle.owner_id)
            .where(
                Vehicle.plate_number == plate,
                Vehicle.verification_status == VerificationStatus.VERIFIED,
            )
        )
    ).first()
    if row is None:
        await record_lookup(db, plate, LookupResult.NOT_FOUND, ip)
        raise VehicleNotFound

    vehicle, owner = row
    subscription = await db.scalar(effective_subscription(vehicle.vehicle_id))
    plan = await db.get(PlanModel, subscription.plan_id) if subscription else None
    result = {
        "vehicle_id": vehicle.vehicle_id,
        "plate_number": vehicle.plate_number,
        "brand_name": vehicle.brand_name,
        "model_name": vehicle.model_name,
        "plan_type": plan.plan_type if plan else None,
        "can_call": await db.scalar(callable_vehicle(plate)) is not None,
    }
    if (
        plan
        and plan.plan_type == PlanType.FREE
        and vehicle.share_contact
        and owner.phone
        and owner.is_verified
    ):
        result["owner"] = {"name": owner.name, "phone": owner.phone}

    await record_lookup(db, plate, LookupResult.FOUND, ip)
    return result
