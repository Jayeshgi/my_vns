from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.config import settings
from app.core.redis import get_redis
from app.db.session import get_db
from app.models.enums import AlertStatus
from app.models.user import User
from app.providers import email as email_provider
from app.schemas.alert import AlertNotification, AlertOut
from app.schemas.auth import OtpCode
from app.schemas.owner import ProfileCreate, ProfileOut, ProfileUpdate
from app.services import alert as alert_service
from app.services import otp as otp_service
from app.services import owner as owner_service
from app.services.exceptions import (
    AlertNotFound,
    AlertNotOwned,
    AlertNotPending,
    EmailAlreadyInUse,
    ProfileAlreadyExists,
    ProfileIncomplete,
    VehicleNotFound,
)

router = APIRouter(prefix="/owners", tags=["owners"])


@router.get("/vehicles/{vehicle_id}/alerts", response_model=list[AlertOut])
async def get_alerts_by_vehicle(
    vehicle_id: UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        return await alert_service.get_alerts_by_vehicle(db, vehicle_id, user)
    except VehicleNotFound as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Vehicle not found") from exc
    except AlertNotOwned as exc:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "Only the vehicle owner can view its alerts",
        ) from exc


@router.get("/alerts", response_model=list[AlertNotification])
async def pending_alerts(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await alert_service.pending_alerts(db, user.user_id)


@router.post("/alerts/{alert_id}/reject", response_model=AlertOut)
async def reject_alert(
    alert_id: UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        return await alert_service.finish_alert(
            db, alert_id, user, AlertStatus.REJECTED
        )
    except AlertNotFound as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Alert not found") from exc
    except AlertNotOwned as exc:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "Only the vehicle owner can reject this alert",
        ) from exc
    except AlertNotPending as exc:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Only pending alerts can be rejected"
        ) from exc


@router.post("/alerts/{alert_id}/resolve", response_model=AlertOut)
async def resolve_alert(
    alert_id: UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        return await alert_service.finish_alert(
            db, alert_id, user, AlertStatus.RESOLVED
        )
    except AlertNotFound as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Alert not found") from exc
    except AlertNotOwned as exc:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "Only the vehicle owner can resolve this alert",
        ) from exc
    except AlertNotPending as exc:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Only pending alerts can be resolved"
        ) from exc


def _to_out(user: User) -> ProfileOut:
    return ProfileOut(
        phone=user.phone,
        name=user.name,
        email=user.email,
        email_verified=user.email_verified,
        has_password=bool(user.password_hash),
        address=user.address,
        city=user.city,
        pincode=user.pincode,
        is_profile_complete=user.is_profile_complete,
    )


@router.post("/profile", response_model=ProfileOut, status_code=status.HTTP_201_CREATED)
async def create_profile(
    body: ProfileCreate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        user = await owner_service.create_profile(db, user, body)
    except ProfileAlreadyExists as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, "Profile already exists") from exc
    except EmailAlreadyInUse as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, "Email already in use") from exc
    return _to_out(user)


@router.get("/profile", response_model=ProfileOut)
async def get_profile(user: User = Depends(get_current_user)):
    return _to_out(user)


@router.patch("/profile", response_model=ProfileOut)
async def update_profile(
    body: ProfileUpdate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        user = await owner_service.update_profile(db, user, body)
    except ProfileIncomplete as exc:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, "Complete your owner details first"
        ) from exc
    except EmailAlreadyInUse as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, "Email already in use") from exc
    return _to_out(user)


@router.post("/profile/email/request", status_code=204)
async def request_email_verification(
    user: User = Depends(get_current_user),
    redis: Redis = Depends(get_redis),
):
    if not settings.smtp_host:
        raise HTTPException(503, "Email delivery is currently unavailable.")
    if not user.email or user.email_verified:
        raise HTTPException(409, "Save an unverified email address first.")

    async def deliver(code: str):
        await email_provider.send_email(
            user.email,
            "Verify your VNS email",
            f"Your email verification code is {code}",
        )

    try:
        await otp_service.request_otp(
            f"email:{user.user_id}", redis, deliver, context=user.email
        )
    except otp_service.DeliveryError as exc:
        raise HTTPException(503, str(exc)) from exc
    except otp_service.OtpError as exc:
        raise HTTPException(429, str(exc)) from exc


@router.post("/profile/email/verify", response_model=ProfileOut)
async def verify_email(
    body: OtpCode,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    redis: Redis = Depends(get_redis),
):
    try:
        address = await otp_service.verify_otp(
            f"email:{user.user_id}", body.code, redis
        )
    except otp_service.OtpError as exc:
        raise HTTPException(400, str(exc)) from exc

    user = await db.get(
        User, user.user_id, with_for_update=True, populate_existing=True
    )
    if not address or address != user.email:
        raise HTTPException(400, "Your email address changed. Request a new code.")
    user.email_verified = True
    await db.commit()
    return _to_out(user)
