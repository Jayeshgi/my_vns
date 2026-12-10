import secrets
from collections.abc import Awaitable, Callable

from redis.asyncio import Redis

OTP_TTL_SECONDS = 300
MAX_ATTEMPTS = 5
REQUEST_LIMIT = 3
REQUEST_WINDOW_SECONDS = 600


class OtpError(Exception):
    pass


class DeliveryError(Exception):
    pass


async def request_otp(
    subject: str,
    redis: Redis,
    deliver: Callable[[str], Awaitable[None]],
    *,
    context: str = "",
):
    code = f"{secrets.randbelow(1_000_000):06d}"
    generation = secrets.token_hex(16)
    key = f"otp:challenge:{subject}"
    allowed = await redis.eval(
        """
        if redis.call('EXISTS', KEYS[3]) == 1 then return -1 end
        local count = redis.call('INCR', KEYS[1])
        if count == 1 then redis.call('EXPIRE', KEYS[1], ARGV[1]) end
        if count > tonumber(ARGV[2]) then return 0 end
        redis.call('HSET', KEYS[2], 'generation', ARGV[3], 'code', ARGV[4], 'attempts', 0, 'context', ARGV[6])
        redis.call('EXPIRE', KEYS[2], ARGV[5])
        redis.call('SET', KEYS[3], ARGV[3], 'EX', 30)
        return 1
    """,
        3,
        f"otp:rl:{subject}",
        key,
        f"otp:resend:{subject}",
        REQUEST_WINDOW_SECONDS,
        REQUEST_LIMIT,
        generation,
        code,
        OTP_TTL_SECONDS,
        context,
    )
    if allowed == -1:
        raise OtpError("Please wait 30 seconds before requesting another code.")
    if not allowed:
        raise OtpError("Too many OTP requests. Try again later.")
    try:
        await deliver(code)
    except Exception:
        await redis.eval(
            """
            if redis.call('HGET', KEYS[1], 'generation') == ARGV[1] then
                redis.call('DEL', KEYS[1])
            end
            return 1
        """,
            1,
            key,
            generation,
        )
        raise DeliveryError(
            "Code delivery failed. Wait 30 seconds and try again."
        ) from None


async def verify_otp(subject: str, code: str, redis: Redis) -> str:
    result = await redis.eval(
        """
        local stored = redis.call('HGET', KEYS[1], 'code')
        if not stored then return -2 end
        if stored == ARGV[1] then
            local context = redis.call('HGET', KEYS[1], 'context') or ''
            redis.call('DEL', KEYS[1])
            return context
        end
        if redis.call('HINCRBY', KEYS[1], 'attempts', 1) >= tonumber(ARGV[2]) then
            redis.call('DEL', KEYS[1]); return -1
        end
        return 0
    """,
        1,
        f"otp:challenge:{subject}",
        code,
        MAX_ATTEMPTS,
    )
    if isinstance(result, str):
        return result
    raise OtpError(
        "Too many attempts. Request a new OTP."
        if result == -1
        else "Code expired or already used. Request a new code."
        if result == -2
        else "Incorrect code. Try again."
    )
