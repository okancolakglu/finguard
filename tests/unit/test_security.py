import uuid
from datetime import UTC, datetime, timedelta

import jwt
import pytest

from app.core.config import Settings
from app.core.exceptions import InvalidTokenError
from app.core.security import (
    create_access_token,
    decode_access_token,
    generate_refresh_token,
    hash_password,
    hash_refresh_token,
    verify_password,
)
from tests.unit.conftest import TEST_JWT_KEY, make_settings

USER_ID = uuid.UUID("6f1c1c43-1d9a-4c55-a1c4-6b0d6b9c2a11")


def _now() -> datetime:
    return datetime.now(UTC)


def _encode(claims: dict[str, object], key: str = TEST_JWT_KEY, algorithm: str = "HS256") -> str:
    return jwt.encode(claims, key, algorithm=algorithm)


def _valid_claims(settings: Settings, **overrides: object) -> dict[str, object]:
    now = _now()
    claims: dict[str, object] = {
        "sub": str(USER_ID),
        "type": "access",
        "iss": settings.jwt_issuer,
        "aud": settings.jwt_audience,
        "iat": now,
        "nbf": now,
        "exp": now + timedelta(minutes=5),
        "jti": str(uuid.uuid4()),
    }
    claims.update(overrides)
    return claims


# ---------------------------------------------------------------- passwords


async def test_password_hash_roundtrip_uses_argon2id() -> None:
    password_hash = await hash_password("correct horse battery staple")

    assert password_hash.startswith("$argon2id$")
    assert await verify_password(password_hash, "correct horse battery staple")
    assert not await verify_password(password_hash, "Correct horse battery staple")


async def test_verify_password_rejects_malformed_hash() -> None:
    assert not await verify_password("not-a-hash", "whatever")


# ---------------------------------------------------------------- access tokens


def test_access_token_roundtrip(settings: Settings) -> None:
    token = create_access_token(USER_ID, settings, _now())

    assert token.expires_in == settings.access_token_ttl_minutes * 60
    assert decode_access_token(token.token, settings) == USER_ID


def test_expired_access_token_is_rejected(settings: Settings) -> None:
    issued_long_ago = _now() - timedelta(minutes=settings.access_token_ttl_minutes + 1)
    token = create_access_token(USER_ID, settings, issued_long_ago)

    with pytest.raises(InvalidTokenError):
        decode_access_token(token.token, settings)


def test_token_signed_with_another_key_is_rejected(settings: Settings) -> None:
    forged = _encode(
        _valid_claims(settings),
        key="attacker-key-0123456789abcdefghijkl",  # gitleaks:allow
    )

    with pytest.raises(InvalidTokenError):
        decode_access_token(forged, settings)


def test_unsigned_alg_none_token_is_rejected(settings: Settings) -> None:
    unsigned = jwt.encode(_valid_claims(settings), key=None, algorithm="none")

    with pytest.raises(InvalidTokenError):
        decode_access_token(unsigned, settings)


@pytest.mark.parametrize(
    "overrides",
    [
        {"aud": "another-service"},
        {"iss": "someone-else"},
        {"type": "refresh"},
        {"sub": "not-a-uuid"},
    ],
    ids=["audience", "issuer", "type", "subject"],
)
def test_tokens_with_wrong_claims_are_rejected(
    settings: Settings, overrides: dict[str, object]
) -> None:
    token = _encode(_valid_claims(settings, **overrides))

    with pytest.raises(InvalidTokenError):
        decode_access_token(token, settings)


@pytest.mark.parametrize("claim", ["exp", "jti", "type", "sub"])
def test_tokens_missing_required_claims_are_rejected(settings: Settings, claim: str) -> None:
    claims = _valid_claims(settings)
    del claims[claim]

    with pytest.raises(InvalidTokenError):
        decode_access_token(_encode(claims), settings)


def test_token_from_settings_with_different_audience_is_rejected() -> None:
    issued = create_access_token(USER_ID, make_settings(jwt_audience="internal"), _now())

    with pytest.raises(InvalidTokenError):
        decode_access_token(issued.token, make_settings())


# ---------------------------------------------------------------- refresh tokens


def test_refresh_tokens_are_random_and_hash_to_sha256_hex() -> None:
    first, second = generate_refresh_token(), generate_refresh_token()

    assert first != second
    assert len(first) >= 64
    digest = hash_refresh_token(first)
    assert len(digest) == 64
    assert digest == hash_refresh_token(first)
    assert first not in digest
