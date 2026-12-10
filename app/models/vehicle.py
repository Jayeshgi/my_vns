from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import DateTime, ForeignKey, String, Uuid, func
from sqlalchemy import Enum as SAEnum
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.enums import VerificationStatus


class Vehicle(Base):
    __tablename__ = "vehicles"

    vehicle_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid4
    )
    owner_id: Mapped[UUID] = mapped_column(ForeignKey("users.user_id"), index=True)
    plate_number: Mapped[str] = mapped_column(String(15), unique=True, index=True)
    brand_name: Mapped[str] = mapped_column(String(80))
    model_name: Mapped[str] = mapped_column(String(80))
    catalog_source: Mapped[str] = mapped_column(
        String(10), default="custom", server_default="custom"
    )
    verification_status: Mapped[VerificationStatus] = mapped_column(
        SAEnum(
            VerificationStatus,
            name="verification_status_enum",
            values_callable=lambda enum_type: [member.value for member in enum_type],
        ),
        default=VerificationStatus.PENDING,
        nullable=False,
    )
    share_contact: Mapped[bool] = mapped_column(default=False, server_default="false")
    alert_cooldown_minutes: Mapped[int] = mapped_column(default=60)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
