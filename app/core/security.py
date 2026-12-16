"""Password hashing, access-token JWTs and opaque refresh tokens."""

import hashlib
import secrets
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from functools import lru_cache
from typing import Final

import anyio
import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from app.core.config import Settings
from app.core.exceptions import InvalidTokenError

ACCESS_TOKEN_TYPE: Final = "access"  # noqa: S105 - a claim label, not a secret
_REFRESH_TOKEN_BYTES: Final = 48
_REQUIRED_CLAIMS: Final = ["exp", "iat", "nbf", "sub", "jti", "iss", "aud", "type"]

# RFC 9106 "low memory" profile (argon2id, t=3, m=64 MiB, p=4).
_password_hasher = PasswordHasher()


# ---------------------------------------------------------------- passwords
# Argon2 is deliberately slow (~50 ms) and CPU-bound: run it off the event loop.


async def hash_password(password: str) -> str:
    return await anyio.to_thread.run_sync(_password_hasher.hash, password)


async def verify_password(password_hash: str, password: str) -> bool:
    try:
        return await anyio.to_thread.run_sync(_password_hasher.verify, password_hash, password)
    except (VerificationError, InvalidHashError):
        return False


def password_needs_rehash(password_hash: str) -> bool:
    """True when the hash was made with weaker parameters than the current ones."""
    return _password_hasher.check_needs_rehash(password_hash)


@lru_cache(maxsize=1)
def _dummy_hash() -> str:
    return _password_hasher.hash(secrets.token_urlsafe(16))


async def burn_password_check(password: str) -> None:
    """Spend the same time as a real verification (login for an unknown email)."""
    dummy_hash = await anyio.to_thread.run_sync(_dummy_hash)
    await verify_password(dummy_hash, password)


# ---------------------------------------------------------------- access tokens


@dataclass(frozen=True, slots=True)
class AccessToken:
    token: str
    expires_in: int  # seconds


def create_access_token(user_id: uuid.UUID, settings: Settings, now: datetime) -> AccessToken:
    ttl = timedelta(minutes=settings.access_token_ttl_minutes)
    claims = {
        "sub": str(user_id),
        "type": ACCESS_TOKEN_TYPE,
        "iss": settings.jwt_issuer,
        "aud": settings.jwt_audience,
        "iat": now,
        "nbf": now,
        "exp": now + ttl,
        "jti": str(uuid.uuid4()),
    }
    token = jwt.encode(
        claims, settings.jwt_secret_key.get_secret_value(), algorithm=settings.jwt_algorithm
    )
    return AccessToken(token=token, expires_in=int(ttl.total_seconds()))


def decode_access_token(token: str, settings: Settings) -> uuid.UUID:
    """Validate signature and claims; return the user id. Raises InvalidTokenError."""
    try:
        claims = jwt.decode(
            token,
            settings.jwt_secret_key.get_secret_value(),
            # A fixed allow-list: never trust the token's own "alg" header.
            algorithms=[settings.jwt_algorithm],
            audience=settings.jwt_audience,
            issuer=settings.jwt_issuer,
            options={"require": _REQUIRED_CLAIMS},
        )
        if claims["type"] != ACCESS_TOKEN_TYPE:
            raise InvalidTokenError
        return uuid.UUID(claims["sub"])
    except (jwt.PyJWTError, ValueError) as exc:
        raise InvalidTokenError from exc


# ---------------------------------------------------------------- refresh tokens


def generate_refresh_token() -> str:
    return secrets.token_urlsafe(_REFRESH_TOKEN_BYTES)


def hash_refresh_token(token: str) -> str:
    """SHA-256 is enough here: the input is 384 random bits, not a guessable password,
    and a deterministic digest lets us look the token up by an indexed column."""
    return hashlib.sha256(token.encode()).hexdigest()
