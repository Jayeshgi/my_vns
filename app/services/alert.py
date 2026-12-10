import ipaddress
from datetime import datetime, timedelta, timezone
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.alert import Alert
from app.models.enums import AlertStatus, VerificationStatus
from app.models.user import User
from app.models.vehicle import Vehicle
from app.schemas.alert import AlertCreate
from app.schemas.vehicle import clean_plate
from app.services.exceptions import (
    AlertNotFound,
    AlertNotOwned,
    AlertNotPending,
    VehicleNotFound,
)


async def create_alert(
    db: AsyncSession,
    body: AlertCreate,
    created_by: str,
) -> Alert:
    try:
        reporting_ip = str(ipaddress.ip_address(created_by))
    except ValueError as exc:
        raise ValueError("A valid reporting IP address is required") from exc

    if not body.plate_number and not body.vehicle_id:
        raise ValueError("A plate number is required")
    query = select(Vehicle)
    if body.plate_number:
        query = query.where(Vehicle.plate_number == clean_plate(body.plate_number))
    if body.vehicle_id:
        query = query.where(Vehicle.vehicle_id == body.vehicle_id)
    vehicle = await db.scalar(query.with_for_update())
    if not vehicle or vehicle.verification_status != VerificationStatus.VERIFIED:
        raise VehicleNotFound
    since = datetime.now(timezone.utc) - timedelta(
        minutes=vehicle.alert_cooldown_minutes
    )
    recent = await db.scalar(
        select(Alert.alert_id)
        .where(
            Alert.vehicle_id == vehicle.vehicle_id,
            Alert.alert_type == body.alert_type,
            Alert.severity == body.severity,
            Alert.created_at > since,
        )
        .limit(1)
    )
    if recent:
        raise HTTPException(
            429, "An alert of this type and severity was recently reported"
        )
    alert = Alert(
        vehicle_id=vehicle.vehicle_id,
        alert_type=body.alert_type,
        message=body.message,
        status=AlertStatus.PENDING,
        severity=body.severity,
        created_by=reporting_ip,
    )
    db.add(alert)
    await db.commit()
    await db.refresh(alert)
    return alert


async def finish_alert(
    db: AsyncSession,
    alert_id: UUID,
    owner: User,
    target: AlertStatus,
) -> Alert:
    result = await db.execute(
        select(Alert, Vehicle.owner_id)
        .join(Vehicle, Vehicle.vehicle_id == Alert.vehicle_id)
        .where(Alert.alert_id == alert_id)
        .with_for_update(of=Alert)
    )
    row = result.first()
    if row is None:
        raise AlertNotFound

    alert, vehicle_owner_id = row
    if vehicle_owner_id != owner.user_id:
        raise AlertNotOwned
    if AlertStatus(alert.status) != AlertStatus.PENDING:
        raise AlertNotPending

    alert.status = target
    if target == AlertStatus.RESOLVED:
        alert.resolved_at = datetime.now(timezone.utc)
    await db.commit()
    await db.refresh(alert)
    return alert


async def get_alerts_by_vehicle(
    db: AsyncSession,
    vehicle_id: UUID,
    owner: User,
) -> list[Alert]:
    vehicle = await db.get(Vehicle, vehicle_id)
    if vehicle is None:
        raise VehicleNotFound
    if vehicle.owner_id != owner.user_id:
        raise AlertNotOwned

    result = await db.scalars(
        select(Alert)
        .where(Alert.vehicle_id == vehicle_id)
        .order_by(Alert.created_at.desc())
    )
    return list(result.all())


async def pending_alerts(db: AsyncSession, owner_id: UUID):
    result = await db.execute(
        select(
            Alert.alert_id,
            Vehicle.plate_number,
            Alert.alert_type,
            Alert.message,
            Alert.severity,
        )
        .join(Vehicle, Vehicle.vehicle_id == Alert.vehicle_id)
        .where(Vehicle.owner_id == owner_id, Alert.status == AlertStatus.PENDING)
        .order_by(Alert.created_at.desc(), Alert.alert_id.desc())
        .limit(51)
    )
    return list(result.mappings())
