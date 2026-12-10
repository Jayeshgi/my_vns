from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, field_serializer


class PaymentLinkCreate(BaseModel):
    subscription_id: UUID


class PaymentLinkOut(BaseModel):
    payment_id: UUID
    subscription_id: UUID
    plan_id: str
    amount: Decimal
    payment_url: str
    expires_at: datetime | None

    @field_serializer("amount", when_used="json")
    def serialize_amount(self, value: Decimal) -> float:
        return float(value)
