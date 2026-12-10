"""Run the exported web app with real, rollback-isolated SQL and Redis and a local SMS inbox."""

import asyncio
import os
import secrets
import socket
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

import uvicorn
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "plate_recognition")]
from desktop_api import app

from app.core.config import settings
from app.core.redis import redis_client
from app.core.security import create_access_token
from app.db.session import engine, get_db
from app.models.enums import PlanStatus, PlanType
from app.models.plan import PlanModel
from app.models.user import User
from app.providers import (
    email as email_provider,
)
from app.providers import (
    get_payment_provider,
    get_sms_provider,
)
from app.providers.mock import MockPaymentProvider


async def run():
    if settings.app_env == "production":
        raise RuntimeError("Use a local or test environment for browser QA.")
    phone = "9" + str(secrets.randbelow(10**9)).zfill(9)
    with (
        tempfile.TemporaryDirectory() as tmp,
        socket.socket() as sock,
        patch.object(settings, "smtp_host", "test.invalid"),
    ):
        inbox = Path(tmp) / "sms.txt"

        async def email_delivery(recipient, subject, message):
            assert recipient == phone + "@example.com"
            inbox.write_text(message.split()[-1])

        with patch.object(email_provider, "send_email", email_delivery):
            await serve_test(phone, inbox, sock)


async def serve_test(phone, inbox, sock):
    class Inbox:
        async def send_sms(self, recipient, message):
            assert recipient == "+91" + phone
            inbox.write_text(message.split()[-1])

    async with engine.connect() as conn:
        transaction = await conn.begin()
        lock = asyncio.Lock()

        async def session():
            async with (
                lock,
                AsyncSession(
                    bind=conn,
                    join_transaction_mode="create_savepoint",
                    expire_on_commit=False,
                ) as db,
            ):
                yield db

        async for db in session():
            reviewer = User(
                email="qa-reviewer-" + phone + "@example.com", email_verified=True
            )
            db.add(reviewer)
            db.add(
                PlanModel(
                    plan_id="qa-" + phone,
                    plan_name="Checkout " + phone,
                    price=17,
                    status=PlanStatus.ACTIVE,
                    plan_type=PlanType.PREMIUM,
                )
            )
            await db.commit()
        settings.admin_user_ids.add(reviewer.user_id)
        app.dependency_overrides.update(
            {
                get_db: session,
                get_sms_provider: Inbox,
                get_payment_provider: MockPaymentProvider,
            }
        )
        sock.bind(("127.0.0.1", 0))
        server = uvicorn.Server(
            uvicorn.Config(app, access_log=False, log_level="warning")
        )
        serving = asyncio.create_task(server.serve(sockets=[sock]))
        try:
            while not server.started:
                if serving.done():
                    await serving
                    raise RuntimeError("Test server stopped")
                await asyncio.sleep(0.05)
            proc = await asyncio.create_subprocess_exec(
                "node",
                str(ROOT / "tests/browser.cjs"),
                env=dict(
                    os.environ,
                    TEST_ORIGIN=f"http://127.0.0.1:{sock.getsockname()[1]}",
                    TEST_PHONE=phone,
                    TEST_INBOX=str(inbox),
                    TEST_REVIEWER_TOKEN=create_access_token(reviewer.user_id),
                ),
            )
            if await proc.wait():
                raise RuntimeError("Browser registration failed")
        finally:
            server.should_exit = True
            await serving
            user_id = await conn.scalar(
                select(User.user_id).where(User.email == phone + "@example.com")
            )
            await transaction.rollback()
            if user_id:
                await redis_client.delete(
                    *[f"otp:{k}:email:{user_id}" for k in ("rl", "challenge", "resend")]
                )
            await redis_client.delete(
                *[
                    f"otp:{k}:login:{phone}@example.com"
                    for k in ("rl", "challenge", "resend")
                ]
            )
            app.dependency_overrides.clear()
            settings.admin_user_ids.discard(reviewer.user_id)
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(run())
