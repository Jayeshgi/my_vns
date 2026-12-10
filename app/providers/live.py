import asyncio
import base64
import json
from datetime import datetime, timezone
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from app.core.config import settings
from app.providers.base import PaymentLinkResult, PaymentProvider, SmsProvider


def provider_request(url, user, secret, data, content_type):
    if not user or not secret:
        raise ValueError("Missing provider credentials")
    auth = base64.b64encode(f"{user}:{secret}".encode()).decode()
    req = Request(
        url,
        data=data,
        headers={"Authorization": f"Basic {auth}", "Content-Type": content_type},
    )
    with urlopen(req, timeout=15) as response:
        return json.load(response)


class TwilioSms(SmsProvider):
    async def send_sms(self, phone, message):
        sid = settings.twilio_account_sid
        body = urlencode(
            {"To": phone, "From": settings.twilio_from, "Body": message}
        ).encode()
        await asyncio.to_thread(
            provider_request,
            f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json",
            sid,
            settings.twilio_auth_token,
            body,
            "application/x-www-form-urlencoded",
        )


class RazorpayLinks(PaymentProvider):
    async def create_payment_link(
        self, *, subscription_id, amount, description, reference
    ):
        if not settings.razorpay_webhook_secret:
            raise ValueError("Missing webhook secret")
        data = json.dumps(
            {
                "amount": int(amount * 100),
                "currency": "INR",
                "accept_partial": False,
                "reference_id": reference,
                "description": description,
                "notes": {"subscription_id": str(subscription_id)},
            }
        ).encode()
        url = "https://api.razorpay.com/v1/payment_links"

        async def request(endpoint, body):
            return await asyncio.to_thread(
                provider_request,
                endpoint,
                settings.razorpay_key_id,
                settings.razorpay_key_secret,
                body,
                "application/json",
            )

        try:
            link = await request(url, data)
        except HTTPError as exc:
            if exc.code != 400:
                raise
            # Recover a previously created link if its response or the local commit was lost.
            matches = await request(
                url + "?" + urlencode({"reference_id": reference}), None
            )
            link = next(
                (
                    entry
                    for entry in matches.get("payment_links", [])
                    if entry.get("reference_id") == reference
                ),
                None,
            )
            if link is None:
                raise
        if link.get("amount") != int(amount * 100) or link.get("currency") != "INR":
            raise ValueError("Provider checkout mismatch")
        expiry = link.get("expire_by")
        return PaymentLinkResult(
            link["id"],
            link["short_url"],
            datetime.fromtimestamp(expiry, timezone.utc) if expiry else None,
        )
