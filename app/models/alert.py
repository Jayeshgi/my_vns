from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import DateTime, ForeignKey, String, Uuid, func
from sqlalchemy import Enum as SAEnum
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.enums import AlertSeverity, AlertStatus, AlertType


class Alert(Base):
    __tablename__ = "alerts"

    alert_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid4
    )
    vehicle_id: Mapped[UUID] = mapped_column(
        ForeignKey("vehicles.vehicle_id"), nullable=False, index=True
    )
    alert_type: Mapped[AlertType] = mapped_column(
        SAEnum(
            AlertType,
            name="alert_type_enum",
            values_callable=lambda enum_type: [member.value for member in enum_type],
        ),
        nullable=False,
    )
    message: Mapped[str | None] = mapped_column(String, nullable=True)
    status: Mapped[AlertStatus] = mapped_column(
        SAEnum(
            AlertStatus,
            name="alert_status_enum",
            values_callable=lambda enum_type: [member.value for member in enum_type],
        ),
        default=AlertStatus.PENDING,
        server_default=AlertStatus.PENDING.value,
        nullable=False,
    )
    severity: Mapped[AlertSeverity] = mapped_column(
        SAEnum(
            AlertSeverity,
            name="alert_severity_enum",
            values_callable=lambda enum_type: [member.value for member in enum_type],
        ),
        nullable=False,
    )
    created_by: Mapped[str] = mapped_column(String(45), nullable=False)
    resolved_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )
