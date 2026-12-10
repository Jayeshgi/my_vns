"""Run as a standalone process against the local configured PostgreSQL and Redis. SQL fixture changes roll back."""

import asyncio
import secrets
import sys
from pathlib import Path
from uuid import UUID, uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "plate_recognition")]
import hashlib
import hmac
import json

import httpx
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.redis import redis_client
from app.core.security import create_access_token
from app.db.session import engine, get_db
from app.main import app
from app.models.user import User
from app.providers import get_payment_provider, get_sms_provider
from app.providers.mock import MockPaymentProvider


class SMS:
    async def send_sms(self, phone, message):
        self.code = message.split()[-1]


async def test():
    if settings.app_env == "production":
        raise RuntimeError("Use a local or test environment for QA.")
    from pydantic import ValidationError

    from app.core.config import Settings

    for provider in ("mock", "twilio"):
        try:
            Settings(
                app_env="production",
                sms_provider=provider,
                twilio_account_sid="",
                twilio_auth_token="",
                twilio_from="",
                smtp_host="",
                smtp_username="",
                smtp_password="",
                smtp_from="",
            )
        except ValidationError as error:
            assert "input_value=" not in str(error)
        else:
            raise AssertionError("Production accepted an unconfigured SMTP provider")
    config = Settings(
        app_env="production",
        sms_provider="mock",
        jwt_secret=secrets.token_urlsafe(48),
        smtp_host="test.invalid",
        smtp_username="test",
        smtp_password="test",
        smtp_from="sender@example.com",
    )
    assert config.smtp_host == "test.invalid"
    from unittest.mock import patch

    from fastapi import HTTPException

    with (
        patch.object(settings, "app_env", "production"),
        patch.object(settings, "payment_provider", "mock"),
    ):
        try:
            get_payment_provider()
        except HTTPException as exc:
            assert exc.status_code == 503
        else:
            raise AssertionError("A production checkout used the mock provider")
    for overrides in (
        {"jwt_secret": "short"},
        {"jwt_secret": "replace-with-a-long-random-development-secret"},
        {"payment_provider": "razorpay", "razorpay_key_secret": ""},
    ):
        try:
            Settings(**(config.model_dump() | overrides))
        except ValidationError:
            pass
        else:
            raise AssertionError("Unsafe production configuration was accepted")
    sms = SMS()
    phone = "9" + str(secrets.randbelow(10**9)).zfill(9)
    async with engine.connect() as db:
        tx = await db.begin()

        async def session():
            async with AsyncSession(
                bind=db,
                join_transaction_mode="create_savepoint",
                expire_on_commit=False,
            ) as s:
                yield s

        async for seed in session():
            seed.add_all(
                [
                    User(phone="+91" + number, is_verified=True)
                    for number in (phone, "7" + phone[1:], "6" + phone[1:])
                ]
            )
            await seed.commit()
        app.dependency_overrides[get_db] = session
        app.dependency_overrides[get_sms_provider] = lambda: sms
        # A unique documentation-range IPv6 address isolates Redis limits from real clients.
        peer = "2001:db8::" + format(secrets.randbelow(65535) + 1, "x")
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app, client=(peer, 12345)),
            base_url="http://test",
        ) as c:
            routes = app.openapi()["paths"]
            for path, methods in routes.items():
                if "/otp/" in path or path.endswith("/auth/email/password"):
                    continue
                # Guest call entry points and per-call keys have their own lifecycle suite.
                if path.startswith("/api/v1/calls") and not path.endswith("/incoming"):
                    continue
                import re

                for method in methods:
                    r = await c.request(
                        method, re.sub(r"\{[^}]+\}", str(uuid4()), path)
                    )
                    if method == "get" and path in (
                        "/api/v1/plans",
                        "/api/v1/plans/{plan_id}",
                    ):
                        assert r.status_code in (200, 404)
                    else:
                        assert r.status_code in (401, 403), (
                            method,
                            path,
                            r.status_code,
                        )
            token = None

            async def hit(method, path, code=200, body=None, **kw):
                r = await c.request(
                    method,
                    path,
                    json=body,
                    headers={"Authorization": "Bearer " + token} if token else {},
                    **kw,
                )
                assert r.status_code == code, (
                    method,
                    path,
                    r.status_code,
                    r.text[:450],
                )
                return (
                    r.json()
                    if r.content
                    and "application/json" in r.headers.get("content-type", "")
                    else None
                )

            a = "/api/v1"
            from app.api.v1.auth import attempt_key

            delivery_key = attempt_key("otp:delivery:ip", peer)
            await redis_client.set(delivery_key, 60, ex=600)
            limited = await c.post(a + "/auth/otp/request", json={"phone": phone})
            assert (
                limited.status_code == 429 and int(limited.headers["Retry-After"]) > 0
            )
            await redis_client.delete(delivery_key)
            with patch.object(settings, "app_env", "production"):
                assert (await c.get(a + "/plans")).status_code == 403
                secure = await c.get("https://test" + a + "/plans")
                assert (
                    secure.status_code == 200
                    and secure.headers["Cache-Control"] == "no-store"
                )
            invalid = await c.post(
                a + "/auth/otp/verify", json=dict(phone=phone, code="private-input")
            )
            assert invalid.status_code == 422 and "private-input" not in invalid.text

            class FailedDelivery:
                async def send_sms(self, phone, message):
                    raise OSError("upstream failed")

            failed_phone = "7" + phone[1:]
            app.dependency_overrides[get_sms_provider] = FailedDelivery
            await hit("POST", a + "/auth/otp/request", 503, dict(phone=failed_phone))
            assert not await redis_client.exists("otp:challenge:+91" + failed_phone)
            app.dependency_overrides[get_sms_provider] = lambda: sms
            await hit(
                "POST",
                a + "/auth/otp/verify",
                400,
                dict(phone=failed_phone, code="123456"),
            )
            await redis_client.delete(
                *[
                    "otp:" + k + ":+91" + failed_phone
                    for k in ("rl", "challenge", "resend")
                ]
            )
            await hit("POST", a + "/auth/otp/request", 204, {"phone": phone})
            await hit("POST", a + "/auth/otp/request", 429, {"phone": phone})
            wrong = "000000" if sms.code != "000000" else "000001"
            await hit(
                "POST", a + "/auth/otp/verify", 400, {"phone": phone, "code": wrong}
            )
            original_code = sms.code
            test_phone = "6" + phone[1:]
            guarded = dict(phone=test_phone)
            await hit("POST", a + "/auth/otp/request", 204, guarded)
            for idx in range(5):
                wrong_guess = "000001" if sms.code == "000000" else "000000"
                detail = await hit(
                    "POST", a + "/auth/otp/verify", 400, dict(guarded, code=wrong_guess)
                )
            assert "Too many attempts" in detail["detail"]
            assert not await redis_client.exists("otp:challenge:+91" + test_phone)
            await redis_client.delete("otp:resend:+91" + test_phone)
            await hit("POST", a + "/auth/otp/request", 204, guarded)
            await redis_client.expire("otp:challenge:+91" + test_phone, 0)
            detail = await hit(
                "POST", a + "/auth/otp/verify", 400, dict(guarded, code=sms.code)
            )
            assert "expired" in detail["detail"]
            await redis_client.delete(
                *[
                    "otp:" + k + ":+91" + test_phone
                    for k in ("rl", "challenge", "resend")
                ]
            )
            sms.code = original_code
            verifications = await asyncio.gather(
                *(
                    c.post(
                        a + "/auth/otp/verify", json={"phone": phone, "code": sms.code}
                    )
                    for _ in range(2)
                )
            )
            assert sorted(r.status_code for r in verifications) == [200, 400]
            token = next(
                r.json()["access_token"] for r in verifications if r.status_code == 200
            )
            me = await hit("GET", a + "/auth/me")
            await hit("GET", "/health")
            await hit("GET", "/health/db")
            pf = a + "/owners/profile"
            await hit("GET", pf)
            assert not me["profile_complete"]
            draft = dict(
                plate_number="MH05AZ0425",
                brand_name="TATA",
                model_name="NEXON",
                plan_id="free",
                reviewed_price=0,
            )
            await hit("POST", a + "/vehicles", 403, draft)
            await hit(
                "POST",
                pf,
                422,
                dict(
                    name="Test", email="invalid", city="Kalyan", pincode="0", address=""
                ),
            )
            await hit(
                "POST",
                pf,
                201,
                dict(
                    name="Test",
                    email=phone + "@example.com",
                    city="Pune",
                    pincode="411001",
                    address="Test road",
                ),
            )
            await hit("PATCH", pf, body={"city": "Kalyan"})
            assert (await hit("GET", a + "/auth/me"))["profile_complete"]
            assert "CITY" in (await hit("GET", a + "/vehicles/catalog"))["HONDA"]
            from unittest.mock import AsyncMock, patch

            from app.providers import email as email_provider

            email_request = pf + "/email/request"
            email_verify = pf + "/email/verify"
            address = phone + "@example.com"
            assert not (await hit("GET", pf))["email_verified"]
            inbox = AsyncMock()
            with (
                patch.object(settings, "smtp_host", "test.invalid"),
                patch.object(email_provider, "send_email", inbox),
            ):
                await hit("POST", email_request, 204)
                sent_address, subject, message = inbox.await_args.args
                assert (sent_address, subject) == (address, "Verify your VNS email")
                verify_code = message.split()[-1]
                changed_address = "new-" + address
                await hit("PATCH", pf, body={"email": changed_address})
                await hit("POST", email_verify, 400, {"code": verify_code})
                email_subject = "email:" + me["user_id"]
                await redis_client.delete("otp:resend:" + email_subject)
                await hit("POST", email_request, 204)
                verify_code = inbox.await_args.args[2].split()[-1]
                assert (await hit("POST", email_verify, body={"code": verify_code}))[
                    "email_verified"
                ]
                await hit("POST", email_verify, 400, {"code": verify_code})
                assert (await hit("PATCH", pf, body={"email": changed_address}))[
                    "email_verified"
                ]

                email_base = a + "/auth/email/otp"

                async def email_otp(destination, purpose):
                    subject = "login:" + destination
                    await redis_client.delete(
                        "otp:resend:" + subject, "otp:rl:" + subject
                    )
                    request = dict(email=destination, purpose=purpose)
                    await hit("POST", email_base + "/request", 204, request)
                    assert inbox.await_args.args[0] == destination
                    credential = (
                        {"password": "Three amber otters beside a lake"}
                        if purpose in ("sign_up", "set_password")
                        else {}
                    )
                    return dict(
                        request, code=inbox.await_args.args[2].split()[-1], **credential
                    )

                login = await email_otp(changed_address, "sign_in")
                email_login = await hit("POST", email_base + "/verify", body=login)
                password_path = a + "/auth/email/password"
                enrolled = await email_otp(changed_address, "set_password")
                await hit(
                    "POST",
                    password_path,
                    401,
                    dict(email=changed_address, password=enrolled["password"]),
                )
                assert not (await hit("GET", pf))["has_password"]
                await hit(
                    "POST",
                    a + "/auth/password/set",
                    409,
                    dict(enrolled, email="another@example.com"),
                )
                await hit("POST", a + "/auth/password/set", body=enrolled)
                assert (await hit("GET", pf))["has_password"]
                assert await hit(
                    "POST",
                    password_path,
                    body=dict(
                        email=changed_address.upper(), password=enrolled["password"]
                    ),
                )
                await hit(
                    "POST",
                    email_base + "/verify",
                    409,
                    await email_otp(changed_address, "set_password"),
                )
                old_token = token
                token = email_login["access_token"]
                assert (await hit("GET", a + "/auth/me"))["user_id"] == me["user_id"]
                await hit("POST", email_base + "/verify", 400, login)
                token = old_token
                await hit("PATCH", pf, body={"email": address})
                await hit(
                    "POST",
                    email_base + "/verify",
                    409,
                    await email_otp(address, "sign_in"),
                )
                await hit(
                    "POST",
                    email_base + "/verify",
                    409,
                    await email_otp(address, "sign_up"),
                )

                failed_address = "undeliverable-" + address
                with patch.object(
                    email_provider,
                    "send_email",
                    AsyncMock(side_effect=OSError("provider unreachable")),
                ):
                    await hit(
                        "POST",
                        email_base + "/request",
                        503,
                        dict(email=failed_address, purpose="sign_up"),
                    )
                    assert not await redis_client.exists(
                        "otp:challenge:login:" + failed_address
                    )
                await redis_client.delete(
                    *["otp:" + k + ":login:" + failed_address for k in ("rl", "resend")]
                )
                new_address = "new-account-" + address
                await hit(
                    "POST",
                    email_base + "/verify",
                    404,
                    await email_otp(new_address, "sign_in"),
                )
                signup = await email_otp(new_address, "sign_up")
                await hit(
                    "POST",
                    email_base + "/verify",
                    409,
                    {
                        k: v
                        for k, v in dict(signup, purpose="sign_in").items()
                        if k != "password"
                    },
                )
                signup = await email_otp(new_address, "sign_up")
                for weak in ("short", "a" * 19, new_address + "12345"):
                    reply = await hit(
                        "POST", email_base + "/verify", 422, dict(signup, password=weak)
                    )
                    assert weak not in str(reply)
                token = (await hit("POST", email_base + "/verify", body=signup))[
                    "access_token"
                ]
                assert await hit(
                    "POST",
                    password_path,
                    body=dict(email=new_address, password=signup["password"]),
                )
                digest = await db.scalar(
                    text("SELECT password_hash FROM users WHERE email=:email"),
                    {"email": new_address},
                )
                assert (
                    digest.startswith("pbkdf2_sha256$")
                    and signup["password"] not in digest
                )
                change_path = a + "/auth/password/change"
                rotation = dict(
                    current_password=signup["password"],
                    new_password="Eight bright cedars around a cabin",
                )
                await hit(
                    "POST",
                    change_path,
                    400,
                    dict(rotation, current_password="incorrect"),
                )
                await hit(
                    "POST",
                    change_path,
                    422,
                    dict(rotation, new_password=signup["password"]),
                )
                rotated = await hit("POST", change_path, body=rotation)
                await hit("GET", pf, 401)
                token = rotated["access_token"]
                await hit(
                    "POST",
                    password_path,
                    401,
                    dict(email=new_address, password=signup["password"]),
                )
                await hit(
                    "POST",
                    password_path,
                    body=dict(email=new_address, password=rotation["new_password"]),
                )
                for _ in range(4):
                    await hit(
                        "POST",
                        password_path,
                        401,
                        dict(email=new_address, password="wrong"),
                    )
                await hit(
                    "POST",
                    password_path,
                    429,
                    dict(email=new_address, password=signup["password"]),
                )
                assert (await hit("GET", pf))["email_verified"]
                assert (await hit("GET", a + "/auth/me"))["phone"] is None
                await hit(
                    "POST",
                    pf,
                    201,
                    dict(
                        name="Email owner",
                        email=new_address,
                        city="Pune",
                        address="Email road",
                        pincode="411001",
                    ),
                )
                await hit("PATCH", pf, 409, {"email": "locked-" + new_address})
                await hit(
                    "POST",
                    email_base + "/verify",
                    409,
                    await email_otp(new_address, "sign_up"),
                )
                assert await hit(
                    "POST",
                    email_base + "/verify",
                    body=await email_otp(new_address, "sign_in"),
                )
                token = old_token
                for subject in (
                    email_subject,
                    *(
                        "login:" + address
                        for address in (address, changed_address, new_address)
                    ),
                ):
                    await redis_client.delete(
                        *[
                            "otp:" + k + ":" + subject
                            for k in ("rl", "challenge", "resend")
                        ]
                    )
            pp = a + "/plans"
            pid = "test-" + uuid4().hex[:8]
            plan = dict(plan_id=pid, plan_name=pid, price=99, plan_type="PREMIUM")
            await hit("POST", pp, 403, plan)
            settings.admin_user_ids.add(UUID(me["user_id"]))
            await hit("POST", pp, 201, plan)
            await hit("PATCH", pp + "/" + pid, body={"description": "Test plan"})
            await hit("GET", pp)
            await hit("GET", pp + "/" + pid)
            free_id = pid + "-free"
            await hit(
                "POST",
                pp,
                201,
                dict(
                    plan, plan_id=free_id, plan_name=free_id, price=0, plan_type="FREE"
                ),
            )
            assert {pid, free_id} <= {p["plan_id"] for p in await hit("GET", pp)}
            custom = dict(
                draft,
                plate_number="MH05ZZ5678",
                plan_id=free_id,
                brand_name="Vintage Motors",
                model_name="Roadster",
            )
            await hit("POST", a + "/vehicles", 422, custom)
            await hit(
                "POST",
                a + "/vehicles",
                422,
                dict(custom, brand_name="TATA", model_name="CITY", custom_vehicle=True),
            )
            await hit("PATCH", pp + "/" + free_id, body={"status": "INACTIVE"})
            assert free_id not in [p["plan_id"] for p in await hit("GET", pp)]
            await hit("POST", a + "/vehicles", 400, dict(custom, custom_vehicle=True))
            await hit("PATCH", pp + "/" + free_id, body={"status": "ACTIVE"})
            assert (
                await hit(
                    "POST", a + "/vehicles", 201, dict(custom, custom_vehicle=True)
                )
            )["subscription_status"] == "ACTIVE"
            await hit("POST", a + "/vehicles", 409, dict(custom, custom_vehicle=True))
            await hit(
                "POST", a + "/vehicles", 409, dict(draft, plan_id=pid, reviewed_price=1)
            )
            v = await hit(
                "POST",
                a + "/vehicles",
                201,
                dict(
                    plate_number="MH05AZ0425",
                    brand_name="TATA",
                    model_name="NEXON",
                    plan_id=pid,
                    reviewed_price=99,
                ),
            )
            vid = v["vehicle_id"]
            sid = v["subscription_id"]
            await hit("GET", a + "/vehicles")
            assert (await hit("GET", a + "/vehicles/by-number/MH05AZ0425"))[
                "subscription_id"
            ] == sid
            await hit("PATCH", pp + "/" + pid, body={"price": 101})
            settings.payment_provider = "razorpay"
            settings.razorpay_webhook_secret = secrets.token_hex(32)
            app.dependency_overrides[get_payment_provider] = MockPaymentProvider
            link = await hit(
                "POST", a + "/payments/links", 201, {"subscription_id": sid}
            )
            assert (
                await hit("POST", a + "/payments/links", 201, {"subscription_id": sid})
            )["payment_id"] == link["payment_id"]
            await hit("GET", a + "/payments/success")
            assert (await hit("GET", a + "/vehicles/by-number/MH05AZ0425"))[
                "subscription_status"
            ] == "PENDING"

            async def callback(kind, amount=9900, currency="INR", valid=True):
                entity = dict(
                    id=link["payment_url"].split("/")[-1],
                    status=kind,
                    amount=amount,
                    amount_paid=amount,
                    currency=currency,
                )
                payload = json.dumps(
                    dict(
                        event="payment_link." + kind,
                        payload={"payment_link": {"entity": entity}},
                    )
                ).encode()
                signature = hmac.new(
                    settings.razorpay_webhook_secret.encode(), payload, hashlib.sha256
                ).hexdigest()
                return await c.post(
                    a + "/payments/webhook",
                    content=payload,
                    headers={"X-Razorpay-Signature": signature if valid else "invalid"},
                )

            assert (await callback("paid", valid=False)).status_code == 401
            assert (await callback("paid", amount=1)).status_code == 409
            assert (await callback("paid", currency="USD")).status_code == 409
            assert (await callback("expired")).status_code == 204
            prev = link["payment_id"]
            link = await hit(
                "POST", a + "/payments/links", 201, {"subscription_id": sid}
            )
            assert prev != link["payment_id"]
            lookup = a + "/public/vehicles/MH05AZ0425"
            await hit("GET", lookup, 404)
            report = dict(
                plate_number="MH 05 AZ 0425", alert_type="ACCIDENT", severity="MINOR"
            )
            await hit("POST", a + "/public/alerts", 404, report)
            await hit(
                "PATCH",
                a + "/vehicles/" + vid + "/review",
                403,
                dict(decision="VERIFIED"),
            )
            original = token
            other = User(phone="8" + phone[1:], is_verified=True)
            async for s in session():
                s.add(other)
                await s.commit()
                token = create_access_token(other.user_id)
            await hit("POST", a + "/payments/links", 404, {"subscription_id": sid})
            await hit("GET", a + "/owners/vehicles/" + vid + "/alerts", 403)
            await hit("GET", a + "/vehicles/by-number/MH05AZ0425", 404)
            await hit(
                "PATCH",
                a + "/vehicles/" + vid + "/contact",
                404,
                dict(share_contact=True),
            )
            await hit("DELETE", a + "/vehicles/" + vid, 404)
            await hit("GET", a + "/plans/admin/list", 403)
            settings.admin_user_ids.add(other.user_id)
            await hit("GET", a + "/vehicles/claims")
            await hit(
                "PATCH",
                a + "/vehicles/" + vid + "/review",
                body=dict(decision="VERIFIED"),
            )
            token = original
            found = await hit("GET", a + "/public/vehicles/MH%2005%20AZ%200425")
            assert found == {
                "vehicle_id": vid,
                "plate_number": "MH05AZ0425",
                "brand_name": "TATA",
                "model_name": "NEXON",
            }
            alert = await hit("POST", a + "/public/alerts", 201, report)
            assert (await hit("GET", a + "/owners/vehicles/" + vid + "/alerts"))[0][
                "alert_id"
            ] == alert["alert_id"]
            assert (await hit("GET", a + "/owners/alerts"))[0][
                "plate_number"
            ] == "MH05AZ0425"
            token = create_access_token(other.user_id)
            assert (await hit("GET", a + "/owners/alerts")) == []
            token = original
            assert (await callback("paid")).status_code == 204
            assert (await callback("paid")).status_code == 204
            await hit("POST", a + "/public/alerts", 429, report)
            assert (
                await hit(
                    "POST", a + "/owners/alerts/" + alert["alert_id"] + "/resolve"
                )
            )["resolved_at"]
            await hit(
                "POST", a + "/owners/alerts/" + alert["alert_id"] + "/reject", 409
            )
            assert await hit("GET", a + "/owners/alerts") == []
            await db.execute(
                text(
                    "UPDATE subscriptions SET expires_at=now() WHERE subscription_id=:id"
                ),
                {"id": UUID(sid)},
            )
            assert "plan_type" not in await hit("GET", lookup)
            await hit(
                "POST", a + "/public/alerts", 201, dict(report, severity="SEVERE")
            )
            await db.execute(
                text(
                    "UPDATE subscriptions SET expires_at=NULL WHERE subscription_id=:id"
                ),
                {"id": UUID(sid)},
            )
            await db.execute(
                text(
                    "INSERT INTO subscriptions(subscription_id,user_id,vehicle_id,plan_id,status,created_at) VALUES (:id,:user,:v,:p,'PENDING',now()+interval '1 minute')"
                ),
                dict(id=uuid4(), user=UUID(me["user_id"]), v=UUID(vid), p=pid),
            )
            assert (await hit("GET", lookup))["plan_type"] == "PREMIUM"
            await db.execute(
                text("UPDATE plans SET plan_type='FREE' WHERE plan_id=:id"), {"id": pid}
            )
            assert "owner" not in await hit("GET", lookup)
            await hit(
                "PATCH",
                a + "/vehicles/" + vid + "/contact",
                body=dict(share_contact=True),
            )
            assert (await hit("GET", lookup))["owner"]["phone"] == "+91" + phone
            await hit(
                "POST",
                a + "/public/alerts",
                201,
                dict(report, alert_type="ILLEGAL_PARKING"),
            )
            await hit(
                "PATCH",
                a + "/vehicles/" + vid + "/contact",
                body=dict(share_contact=False),
            )
            assert "owner" not in await hit("GET", lookup)
            token = create_access_token(other.user_id)
            await hit(
                "PATCH",
                a + "/vehicles/" + vid + "/review",
                body=dict(decision="REJECTED"),
            )
            await hit("GET", lookup, 404)
            await hit("POST", a + "/public/alerts", 404, report)
            token = original
            await hit("DELETE", a + "/vehicles/" + vid, 409)
            await db.execute(
                text("DELETE FROM alerts WHERE vehicle_id=:id"), {"id": UUID(vid)}
            )
            await hit("DELETE", a + "/vehicles/" + vid, 204)
            await hit("DELETE", pp + "/" + pid, 409)
            new = pid + "b"
            await hit("POST", pp, 201, dict(plan, plan_id=new, plan_name=new))
            await hit("DELETE", pp + "/" + new, 204)
            await hit(
                "POST",
                a + "/vehicles",
                400,
                dict(draft, plan_id=new, reviewed_price=99),
            )
        await tx.rollback()
    await redis_client.delete(
        *["otp:" + k + ":+91" + phone for k in ("rl", "challenge", "resend")]
    )
    print(
        "Passed email sign-up, sign-in, legacy account protection, OTP replay, owner-only alerts, checkout, consent and expiry checks."
    )


if __name__ == "__main__":
    asyncio.run(test())
