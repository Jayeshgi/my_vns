from datetime import datetime
from decimal import Decimal
from typing import Annotated

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    field_serializer,
    field_validator,
    model_validator,
)

from app.models.enums import PlanStatus, PlanType


def normalize_plan_id(value: str) -> str:
    if not isinstance(value, str):
        raise ValueError("Choose an available plan")
    normalized = value.strip().lower()
    if not normalized:
        raise ValueError("Plan ID cannot be empty")
    if len(normalized) > 50:
        raise ValueError("Plan ID must be at most 50 characters")
    if any(char.isspace() for char in normalized):
        raise ValueError("Plan ID cannot contain internal spaces")
    return normalized


PlanId = Annotated[str, BeforeValidator(normalize_plan_id)]


class PlanCreate(BaseModel):
    plan_id: PlanId
    plan_name: str = Field(max_length=100)
    plan_type: PlanType
    price: Decimal = Field(max_digits=10, decimal_places=2)
    description: str | None = None
    status: PlanStatus = PlanStatus.ACTIVE

    @field_validator("plan_id")
    @classmethod
    def clean_plan_id(cls, value: str) -> str:
        return normalize_plan_id(value)

    @field_validator("plan_name")
    @classmethod
    def clean_plan_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Plan name cannot be empty")
        return value

    @field_validator("status")
    @classmethod
    def reject_deleted_status(cls, value: PlanStatus) -> PlanStatus:
        if value == PlanStatus.DELETED:
            raise ValueError("New plans cannot be created as deleted")
        return value

    @field_validator("price")
    @classmethod
    def check_price(cls, value: Decimal) -> Decimal:
        if value < 0:
            raise ValueError("Price must be zero or greater")
        if value.as_tuple().exponent < -2:
            raise ValueError("Price must have at most 2 decimal places")
        return value


class PlanUpdate(BaseModel):
    plan_name: str | None = Field(default=None, max_length=100)
    price: Decimal | None = Field(None, max_digits=10, decimal_places=2)
    description: str | None = None
    status: PlanStatus | None = None

    @field_validator("plan_name")
    @classmethod
    def clean_plan_name(cls, value: str | None) -> str | None:
        if value is None:
            return value
        value = value.strip()
        if not value:
            raise ValueError("Plan name cannot be empty")
        return value

    @field_validator("price")
    @classmethod
    def check_price(cls, value: Decimal | None) -> Decimal | None:
        if value is None:
            return value
        if value < 0:
            raise ValueError("Price must be zero or greater")
        if value.as_tuple().exponent < -2:
            raise ValueError("Price must have at most 2 decimal places")
        return value

    @field_validator("status")
    @classmethod
    def reject_deleted_status(cls, value: PlanStatus | None) -> PlanStatus | None:
        if value == PlanStatus.DELETED:
            raise ValueError("Plans cannot be updated to deleted status")
        return value

    @model_validator(mode="after")
    def require_change(self):
        if not self.model_fields_set:
            raise ValueError("Send at least one field to update")
        for field in ("plan_name", "price", "status"):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} cannot be null")
        return self


class PlanOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    plan_id: str
    plan_name: str
    plan_type: PlanType
    price: Decimal = Field(max_digits=10, decimal_places=2)
    status: PlanStatus
    description: str | None
    created_at: datetime
    updated_at: datetime

    @field_serializer("price", when_used="json")
    def serialize_price(self, value: Decimal) -> float:
        return float(value)
