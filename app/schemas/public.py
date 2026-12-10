from uuid import UUID

from pydantic import BaseModel

from app.models.enums import PlanType


class OwnerOut(BaseModel):
    name: str | None
    phone: str


class PublicVehicleOut(BaseModel):
    vehicle_id: UUID
    plate_number: str
    brand_name: str
    model_name: str
    can_call: bool
    plan_type: PlanType | None = None
    owner: OwnerOut | None = None
