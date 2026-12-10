from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, require_admin
from app.db.session import get_db
from app.models.enums import VerificationStatus
from app.models.user import User
from app.models.vehicle import Vehicle
from app.schemas.vehicle import VehicleCreate, VehicleOut, VehicleRegisteredOut
from app.services import vehicle as vehicle_service
from app.services.exceptions import (
    PlanInactive,
    PlanNotFound,
    PriceChanged,
    ProfileIncomplete,
    VehicleAlreadyExists,
    VehicleNotFound,
)

router = APIRouter(prefix="/vehicles", tags=["vehicles"])


@router.post(
    "", response_model=VehicleRegisteredOut, status_code=status.HTTP_201_CREATED
)
async def register_vehicle(
    body: VehicleCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        return await vehicle_service.register_vehicle(db, current_user, body)
    except PlanNotFound as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Plan not found") from exc
    except PriceChanged as exc:
        raise HTTPException(
            409, "Plan price changed. Review the current plans."
        ) from exc
    except PlanInactive as exc:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, "Plan is not available"
        ) from exc
    except ProfileIncomplete as exc:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "Complete your owner details first"
        ) from exc
    except VehicleAlreadyExists as exc:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "This vehicle number is already registered"
        ) from exc


@router.get("", response_model=list[VehicleOut])
async def list_my_vehicles(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await vehicle_service.list_vehicles(db, user.user_id)


@router.get("/by-number/{plate_number}", response_model=VehicleOut)
async def get_my_vehicle_by_number(
    plate_number: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        return await vehicle_service.get_by_number(db, plate_number, user.user_id)
    except VehicleNotFound as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Vehicle not found") from exc


@router.delete("/{vehicle_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_vehicle(
    vehicle_id: UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        await vehicle_service.delete_vehicle(db, vehicle_id, user.user_id)
    except IntegrityError as exc:
        await db.rollback()
        if getattr(exc.orig, "sqlstate", None) != "23503":
            raise
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Vehicle has linked history and cannot be removed"
        ) from exc
    except VehicleNotFound as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Vehicle not found") from exc


class ClaimReview(BaseModel):
    decision: Literal["VERIFIED", "REJECTED"]


class ContactPreference(BaseModel):
    share_contact: bool


@router.get("/claims", dependencies=[Depends(require_admin)])
async def pending_claims(db: AsyncSession = Depends(get_db)):
    rows = await db.execute(
        select(
            Vehicle.vehicle_id, Vehicle.plate_number, User.name, User.phone, User.email
        )
        .join(User, Vehicle.owner_id == User.user_id)
        .where(Vehicle.verification_status == VerificationStatus.PENDING)
    )
    return [dict(row) for row in rows.mappings()]


@router.patch("/{vehicle_id}/review")
async def review(
    vehicle_id: UUID,
    body: ClaimReview,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    vehicle = await db.get(Vehicle, vehicle_id, with_for_update=True)
    if not vehicle:
        raise HTTPException(404, "Vehicle not found")
    if vehicle.owner_id == admin.user_id:
        raise HTTPException(403, "A different administrator must review your claim")
    vehicle.verification_status = VerificationStatus(body.decision)
    if body.decision == "REJECTED":
        vehicle.share_contact = False
    await db.commit()
    return {"verification_status": vehicle.verification_status}


@router.patch("/{vehicle_id}/contact")
async def contact(
    vehicle_id: UUID,
    body: ContactPreference,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    vehicle = await db.get(Vehicle, vehicle_id, with_for_update=True)
    if not vehicle or vehicle.owner_id != user.user_id:
        raise HTTPException(404, "Vehicle not found")
    if body.share_contact and not (user.phone and user.is_verified):
        raise HTTPException(409, "Contact sharing requires a verified phone number")
    vehicle.share_contact = body.share_contact
    await db.commit()
    return {"share_contact": vehicle.share_contact}


@router.get("/catalog", dependencies=[Depends(get_current_user)])
def vehicle_catalog():
    from app.catalog import CATALOG

    return CATALOG
