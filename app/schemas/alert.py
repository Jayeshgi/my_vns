from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import AlertSeverity, AlertStatus, AlertType


class AlertCreate(BaseModel):
    vehicle_id: UUID | None = None
    plate_number: str | None = None
    alert_type: AlertType
    message: str | None = Field(default=None, max_length=2000)
    severity: AlertSeverity


class AlertOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    alert_id: UUID
    vehicle_id: UUID
    alert_type: AlertType
    message: str | None
    status: AlertStatus
    severity: AlertSeverity
    resolved_at: datetime | None
    created_at: datetime
    updated_at: datetime


class AlertNotification(BaseModel):
    alert_id: UUID
    plate_number: str
    alert_type: AlertType
    message: str | None
    severity: AlertSeverity
