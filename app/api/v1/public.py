from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.schemas.alert import AlertCreate, AlertOut
from app.schemas.public import PublicVehicleOut
from app.services import alert as alert_service
from app.services import public as public_service
from app.services.exceptions import VehicleNotFound

router = APIRouter(prefix="/public", tags=["public"])


@router.post("/alerts", response_model=AlertOut, status_code=status.HTTP_201_CREATED)
async def create_public_alert(
    body: AlertCreate,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    if request.client is None:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, "Unable to determine reporting IP address"
        )

    try:
        return await alert_service.create_alert(db, body, request.client.host)
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    except VehicleNotFound as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Vehicle not found") from exc


@router.get(
    "/vehicles/{plate_number}",
    response_model=PublicVehicleOut,
    response_model_exclude_none=True,
)
async def get_vehicle_details(
    plate_number: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    try:
        return await public_service.lookup_vehicle(
            db,
            plate_number,
            request.client.host if request.client else None,
        )
    except VehicleNotFound as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Vehicle not found") from exc
