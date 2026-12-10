import logging
from decimal import Decimal
from uuid import UUID, uuid4

from app.providers.base import PaymentLinkResult, PaymentProvider, SmsProvider

logger = logging.getLogger(__name__)


class MockSmsProvider(SmsProvider):
    async def send_sms(self, phone: str, message: str) -> None:
        logger.warning("LOCAL MOCK SMS ending %s: %s", phone[-2:], message)


class MockPaymentProvider(PaymentProvider):
    async def create_payment_link(
        self,
        *,
        subscription_id: UUID,
        amount: Decimal,
        description: str,
        reference: str,
    ) -> PaymentLinkResult:
        provider_link_id = f"mock_{uuid4().hex}"
        return PaymentLinkResult(
            provider_link_id=provider_link_id,
            payment_url=f"https://mock-pay.local/pay/{provider_link_id}",
            expires_at=None,
        )
