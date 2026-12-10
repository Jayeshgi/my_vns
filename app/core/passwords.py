import gzip
import hashlib
import hmac
import secrets
import unicodedata
from pathlib import Path

from anyio import CapacityLimiter, to_thread

ITERATIONS = 600_000
with gzip.open(
    Path(__file__).with_name("common-passwords.txt.gz"), "rt", encoding="utf8"
) as source:
    COMMON = frozenset(line.strip() for line in source)
_workers = CapacityLimiter(4)


def check_new_password(password: str, email: str) -> None:
    value = unicodedata.normalize("NFC", password)
    if not 8 <= len(value) <= 128:
        raise ValueError("Use a password between 8 and 128 characters.")
    folded = value.strip().casefold()
    local = email.split("@")[0].casefold()
    if (
        len(set(folded)) < 4
        or folded in COMMON
        or email.casefold() in folded
        or (len(local) >= 4 and local in folded)
    ):
        raise ValueError(
            "Choose a less predictable passphrase that avoids your email address."
        )


def _derive(password: str, salt: bytes, iterations: int) -> bytes:
    raw = unicodedata.normalize("NFC", password).encode("utf8")
    return hashlib.pbkdf2_hmac("sha256", raw, salt, iterations)


async def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = await to_thread.run_sync(
        _derive, password, salt, ITERATIONS, limiter=_workers
    )
    return f"pbkdf2_sha256${ITERATIONS}${salt.hex()}${digest.hex()}"


async def matches_password(password: str, stored: str | None) -> bool:
    # Run the same KDF even when the account has no usable credential.
    salt, rounds, expected = bytes(16), ITERATIONS, bytes(32)
    if stored:
        algorithm, work, salt_hex, digest_hex = stored.split("$")
        if algorithm != "pbkdf2_sha256":
            raise ValueError("Unsupported stored password format")
        salt, rounds, expected = (
            bytes.fromhex(salt_hex),
            int(work),
            bytes.fromhex(digest_hex),
        )
    actual = await to_thread.run_sync(_derive, password, salt, rounds, limiter=_workers)
    return hmac.compare_digest(actual, expected) and bool(stored)
