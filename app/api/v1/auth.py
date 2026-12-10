import hashlib
import unicodedata

from fastapi import APIRouter, Depends, HTTPException, Request, status
from redis.asyncio import Redis
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.config import settings
from app.core.passwords import check_new_password, hash_password, matches_password
from app.core.redis import get_redis
from app.core.security import create_access_token
from app.db.session import get_db
from app.models.user import User
from app.providers import email as email_provider
from app.providers import get_sms_provider
from app.providers.base import SmsProvider
from app.schemas.auth import (
    EmailOtpRequest,
    EmailOtpVerify,
    OtpRequest,
    OtpVerify,
    PasswordChange,
    PasswordLogin,
    TokenResponse,
)
from app.services import otp as otp_service

router = APIRouter(prefix="/auth", tags=["auth"])


async def check_rate_limit(
    redis: Redis, keys: list[str], limits: list[int], message: str
):
    wait = await redis.eval(
        """
        for i, key in ipairs(KEYS) do
            local count = redis.call('INCR', key)
            if count == 1 then redis.call('EXPIRE', key, 600) end
            if count > tonumber(ARGV[i]) then return redis.call('TTL', key) end
        end
        return 0
    """,
        len(keys),
        *keys,
        *limits,
    )
    if wait:
        raise HTTPException(429, message, headers={"Retry-After": str(wait)})


def attempt_key(prefix: str, value: str) -> str:
    return prefix + ":" + hashlib.sha256(value.encode()).hexdigest()


async def limit_password_attempts(email: str, request: Request, redis: Redis):
    peer = request.client.host if request.client else "unknown"
    keys = [
        attempt_key("password:attempts:ip", peer),
        attempt_key("password:attempts:email", email),
    ]
    await check_rate_limit(
        redis,
        keys,
        [100, 10],
        "Too many sign-in attempts. Use an email code or try again later.",
    )


async def limit_code_delivery(request: Request, redis: Redis = Depends(get_redis)):
    peer = request.client.host if request.client else "unknown"
    await check_rate_limit(
        redis,
        [attempt_key("otp:delivery:ip", peer)],
        [60],
        "Too many code requests from this network. Try again later.",
    )


@router.post("/email/password", response_model=TokenResponse)
async def password_login(
    body: PasswordLogin,
    request: Request,
    redis: Redis = Depends(get_redis),
    db: AsyncSession = Depends(get_db),
):
    await limit_password_attempts(body.email, request, redis)
    user = await db.scalar(
        select(User).where(User.email == body.email, User.email_verified.is_(True))
    )
    if not await matches_password(
        body.password.get_secret_value(), user.password_hash if user else None
    ):
        raise HTTPException(
            401, "Email or password is incorrect. You can also use an email code."
        )
    return TokenResponse(
        access_token=create_access_token(user.user_id, user.session_version)
    )


@router.post("/password/change", response_model=TokenResponse)
async def change_password(
    body: PasswordChange,
    request: Request,
    user: User = Depends(get_current_user),
    redis: Redis = Depends(get_redis),
    db: AsyncSession = Depends(get_db),
):
    user = await db.get(
        User, user.user_id, with_for_update=True, populate_existing=True
    )
    if not user.email_verified or not user.password_hash:
        raise HTTPException(409, "Verify your email and set your first password.")
    await limit_password_attempts(user.email, request, redis)
    current = body.current_password.get_secret_value()
    replacement = body.new_password.get_secret_value()
    try:
        check_new_password(replacement, user.email)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    if not await matches_password(current, user.password_hash):
        raise HTTPException(400, "The current password is incorrect.")
    if unicodedata.normalize("NFC", current) == unicodedata.normalize(
        "NFC", replacement
    ):
        raise HTTPException(422, "Choose a different new password.")
    user.password_hash = await hash_password(replacement)
    user.session_version += 1
    await db.commit()
    return TokenResponse(
        access_token=create_access_token(user.user_id, user.session_version)
    )


@router.post(
    "/email/otp/request",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(limit_code_delivery)],
)
async def request_email_otp(
    body: EmailOtpRequest,
    redis: Redis = Depends(get_redis),
    db: AsyncSession = Depends(get_db),
):
    if not settings.smtp_host:
        raise HTTPException(
            503, "Email sign-in is unavailable. Contact the VNS administrator."
        )

    account_id = await db.scalar(select(User.user_id).where(User.email == body.email))
    await db.rollback()

    async def deliver(code: str):
        await email_provider.send_email(
            body.email, "VNS verification code", f"Your VNS verification code is {code}"
        )

    try:
        await otp_service.request_otp(
            f"login:{body.email}",
            redis,
            deliver,
            context=f"{body.purpose}:{account_id or ''}",
        )
    except otp_service.DeliveryError as exc:
        raise HTTPException(503, str(exc)) from exc
    except otp_service.OtpError as exc:
        raise HTTPException(429, str(exc)) from exc


@router.post("/email/otp/verify", response_model=TokenResponse)
async def verify_email_otp(
    body: EmailOtpVerify,
    redis: Redis = Depends(get_redis),
    db: AsyncSession = Depends(get_db),
):
    try:
        context = await otp_service.verify_otp(f"login:{body.email}", body.code, redis)
    except otp_service.OtpError as exc:
        raise HTTPException(400, str(exc)) from exc

    user = await db.scalar(
        select(User).where(User.email == body.email).with_for_update()
    )
    account_id = user.user_id if user else None
    if context != f"{body.purpose}:{account_id or ''}":
        raise HTTPException(409, "The sign-in details changed. Request a new code.")

    if user and not user.email_verified:
        raise HTTPException(
            409,
            "This email is linked to an existing account. Use your previous sign-in method and verify it in Profile.",
        )
    if body.purpose == "sign_up":
        if user:
            raise HTTPException(
                409, "An account already uses this email. Select Sign in."
            )
        digest = await hash_password(body.password.get_secret_value())
        query = insert(User).values(
            email=body.email, email_verified=True, password_hash=digest
        )
        account_id = await db.scalar(
            query.on_conflict_do_nothing(index_elements=[User.email]).returning(
                User.user_id
            )
        )
        if account_id is None:
            raise HTTPException(
                409, "An account already uses this email. Select Sign in."
            )
    elif not user:
        raise HTTPException(404, "There is no account for this email. Select Sign up.")
    elif body.purpose == "set_password":
        if user.password_hash:
            raise HTTPException(
                409,
                "This account already has a password. Sign in with your password or an email code.",
            )
        user.password_hash = await hash_password(body.password.get_secret_value())

    await db.commit()
    return TokenResponse(
        access_token=create_access_token(
            account_id, user.session_version if user else 0
        )
    )


@router.post("/password/set", response_model=TokenResponse)
async def set_profile_password(
    body: EmailOtpVerify,
    user: User = Depends(get_current_user),
    redis: Redis = Depends(get_redis),
    db: AsyncSession = Depends(get_db),
):
    user = await db.get(
        User, user.user_id, with_for_update=True, populate_existing=True
    )
    if (
        body.purpose != "set_password"
        or body.email != user.email
        or not user.email_verified
    ):
        raise HTTPException(409, "Use your verified profile email to set a password.")
    return await verify_email_otp(body, redis, db)


def require_legacy_phone_login():
    if settings.app_env == "production" and settings.sms_provider != "twilio":
        raise HTTPException(
            503, "Phone recovery is unavailable. Contact the VNS administrator."
        )


@router.post(
    "/otp/request",
    status_code=204,
    dependencies=[Depends(require_legacy_phone_login), Depends(limit_code_delivery)],
)
async def request_otp(
    body: OtpRequest,
    redis: Redis = Depends(get_redis),
    sms: SmsProvider = Depends(get_sms_provider),
    db: AsyncSession = Depends(get_db),
):
    account_id = await db.scalar(select(User.user_id).where(User.phone == body.phone))
    await db.rollback()

    async def deliver(code: str):
        if account_id:
            await sms.send_sms(body.phone, f"Your verification code is {code}")

    try:
        await otp_service.request_otp(
            body.phone, redis, deliver, context=str(account_id or "")
        )
    except otp_service.DeliveryError as exc:
        raise HTTPException(503, str(exc)) from exc
    except otp_service.OtpError as exc:
        raise HTTPException(429, str(exc)) from exc


@router.post(
    "/otp/verify",
    response_model=TokenResponse,
    dependencies=[Depends(require_legacy_phone_login)],
)
async def verify_otp(
    body: OtpVerify,
    redis: Redis = Depends(get_redis),
    db: AsyncSession = Depends(get_db),
):
    try:
        account_id = await otp_service.verify_otp(body.phone, body.code, redis)
    except otp_service.OtpError as exc:
        raise HTTPException(400, str(exc)) from exc

    user = await db.scalar(
        select(User).where(User.phone == body.phone).with_for_update()
    )
    if user is None:
        raise HTTPException(
            404, "There is no existing account for this number. Sign up with email."
        )
    if account_id != str(user.user_id):
        raise HTTPException(409, "This account changed. Request a new code.")
    user.is_verified = True
    await db.commit()
    return TokenResponse(
        access_token=create_access_token(user.user_id, user.session_version)
    )


@router.get("/me")
async def me(user: User = Depends(get_current_user)):
    return {
        "user_id": user.user_id,
        "phone": user.phone,
        "name": user.name,
        "profile_complete": user.is_profile_complete,
        "is_admin": user.user_id in settings.admin_user_ids,
    }
