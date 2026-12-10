import re
from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.catalog import CATALOG
from app.models.enums import SubscriptionStatus
from app.schemas.plan import PlanId


def clean_plate(raw: str) -> str:
    return re.sub(r"[^A-Za-z0-9]", "", raw).upper()


class VehicleCreate(BaseModel):
    plate_number: str
    brand_name: str
    model_name: str
    custom_vehicle: bool = False
    plan_id: PlanId
    reviewed_price: Decimal = Field(ge=0, max_digits=10, decimal_places=2)

    @field_validator("brand_name", "model_name")
    @classmethod
    def clean_name(cls, value):
        value = " ".join(value.split()).upper()
        if (
            not 1 <= len(value) <= 80
            or not any(c.isalnum() for c in value)
            or not value.isprintable()
        ):
            raise ValueError("Enter a vehicle name of 1 to 80 characters")
        return value

    @model_validator(mode="after")
    def check_pair(self):
        if self.model_name not in CATALOG.get(self.brand_name, ()):
            if not self.custom_vehicle:
                raise ValueError("Choose a model from this brand or use Other")
            if self.brand_name in CATALOG and any(
                self.model_name in models for models in CATALOG.values()
            ):
                raise ValueError("The selected model belongs to a different brand")
        return self

    @field_validator("plate_number")
    @classmethod
    def normalize_plate(cls, v: str) -> str:
        if not re.fullmatch(r"[A-Za-z0-9 -]+", v):
            raise ValueError("Use letters, digits, spaces or hyphens")
        v = clean_plate(v)
        if (
            not 4 <= len(v) <= 15
            or not re.search(r"[A-Z]", v)
            or not re.search(r"[0-9]", v)
        ):
            raise ValueError(
                "Enter a registration number of up to 15 letters and digits"
            )
        return v


class VehicleOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    vehicle_id: UUID
    plate_number: str
    brand_name: str
    model_name: str
    created_at: datetime
    plan_id: str | None
    subscription_id: UUID | None = None
    verification_status: str
    plan_name: str | None = None
    plan_price: float | None = None
    expires_at: datetime | None = None
    effective_plan_id: str | None = None
    share_contact: bool
    subscription_status: SubscriptionStatus | None


class VehicleRegisteredOut(VehicleOut):
    subscription_id: UUID
