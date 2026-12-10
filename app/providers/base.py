from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from uuid import UUID


class SmsProvider(ABC):
    @abstractmethod
    async def send_sms(self, phone: str, message: str) -> None: ...


@dataclass(frozen=True)
class PaymentLinkResult:
    provider_link_id: str
    payment_url: str
    expires_at: datetime | None


class PaymentProvider(ABC):
    @abstractmethod
    async def create_payment_link(
        self,
        *,
        subscription_id: UUID,
        amount: Decimal,
        description: str,
        reference: str,
    ) -> PaymentLinkResult: ...
