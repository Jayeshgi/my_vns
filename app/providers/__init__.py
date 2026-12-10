from fastapi import HTTPException

from app.core.config import settings
from app.providers.base import PaymentProvider, SmsProvider
from app.providers.live import RazorpayLinks, TwilioSms
from app.providers.mock import MockPaymentProvider, MockSmsProvider


def get_sms_provider() -> SmsProvider:
    return TwilioSms() if settings.sms_provider == "twilio" else MockSmsProvider()


def get_payment_provider() -> PaymentProvider:
    if settings.payment_provider == "mock" and settings.app_env == "production":
        raise HTTPException(503, "Paid checkout is currently unavailable.")
    return (
        RazorpayLinks()
        if settings.payment_provider == "razorpay"
        else MockPaymentProvider()
    )
