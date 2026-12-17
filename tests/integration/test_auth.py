import asyncio

from httpx import AsyncClient
from sqlalchemy import text

from app.core.resources import AppResources
from tests.integration.helpers import PASSWORD, bearer, login, register, signed_in

REGISTER = "/api/v1/auth/register"
LOGIN = "/api/v1/auth/login"
REFRESH = "/api/v1/auth/refresh"
LOGOUT = "/api/v1/auth/logout"
ME = "/api/v1/users/me"


async def _refresh(client: AsyncClient, token: str) -> tuple[int, dict[str, object]]:
    response = await client.post(REFRESH, json={"refresh_token": token})
    return response.status_code, response.json()


# ---------------------------------------------------------------- registration


async def test_register_creates_user_without_exposing_secrets(client: AsyncClient) -> None:
    response = await client.post(
        REGISTER, json={"email": "Alice@FinGuard.io", "password": PASSWORD}
    )

    assert response.status_code == 201
    body = response.json()
    assert body["email"] == "alice@finguard.io"
    assert body["role"] == "USER"
    assert body["is_active"] is True
    assert "password" not in response.text
    assert "argon2" not in response.text


async def test_register_rejects_duplicate_email_case_insensitively(client: AsyncClient) -> None:
    await register(client, "bob@finguard.io")

    response = await client.post(REGISTER, json={"email": "BOB@finguard.io", "password": PASSWORD})

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "email_already_registered"


async def test_register_rejects_short_password(client: AsyncClient) -> None:
    response = await client.post(REGISTER, json={"email": "c@finguard.io", "password": "short"})

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


async def test_register_rejects_a_common_password_without_echoing_it(
    client: AsyncClient,
) -> None:
    password = "Password1234"
    response = await client.post(REGISTER, json={"email": "c@finguard.io", "password": password})

    assert response.status_code == 422
    assert response.json()["error"]["message"] == "body.password: This password is too common."
    assert password not in response.text


async def test_responses_carry_security_headers(client: AsyncClient) -> None:
    response = await client.post(LOGIN, json={"email": "x@finguard.io", "password": "nope"})

    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert (
        response.headers["Content-Security-Policy"] == "default-src 'none'; frame-ancestors 'none'"
    )
    assert response.headers["Cache-Control"] == "no-store"
    assert "Strict-Transport-Security" not in response.headers  # production only


async def test_password_is_stored_as_argon2id_hash(
    client: AsyncClient, resources: AppResources
) -> None:
    await register(client, "dora@finguard.io")

    async with resources.engine.connect() as connection:
        stored = await connection.scalar(
            text("SELECT password_hash FROM users WHERE email = 'dora@finguard.io'")
        )

    assert isinstance(stored, str)
    assert stored.startswith("$argon2id$")
    assert PASSWORD not in stored


# ---------------------------------------------------------------- login + access tokens


async def test_login_returns_tokens_that_authenticate(client: AsyncClient) -> None:
    user = await signed_in(client, "erin@finguard.io")

    response = await client.get(ME, headers=user.headers)

    assert response.status_code == 200
    assert response.json()["email"] == "erin@finguard.io"


async def test_login_errors_do_not_reveal_whether_email_exists(client: AsyncClient) -> None:
    await register(client, "frank@finguard.io")

    wrong_password = await client.post(
        LOGIN, json={"email": "frank@finguard.io", "password": "wrong password!!"}
    )
    unknown_email = await client.post(
        LOGIN, json={"email": "nobody@finguard.io", "password": PASSWORD}
    )

    assert wrong_password.status_code == unknown_email.status_code == 401
    assert wrong_password.json()["error"]["code"] == unknown_email.json()["error"]["code"]
    assert wrong_password.json()["error"]["message"] == unknown_email.json()["error"]["message"]


async def test_protected_route_requires_bearer_token(client: AsyncClient) -> None:
    missing = await client.get(ME)
    garbage = await client.get(ME, headers=bearer("not.a.jwt"))

    for response in (missing, garbage):
        assert response.status_code == 401
        assert response.headers["WWW-Authenticate"] == "Bearer"
        assert response.json()["error"]["code"] == "invalid_token"


async def test_deactivated_user_is_locked_out_immediately(
    client: AsyncClient, resources: AppResources
) -> None:
    user = await signed_in(client, "gina@finguard.io")
    async with resources.engine.begin() as connection:
        await connection.execute(
            text("UPDATE users SET is_active = false WHERE id = :id"), {"id": user.id}
        )

    still_valid_token = await client.get(ME, headers=user.headers)
    new_login = await client.post(LOGIN, json={"email": user.email, "password": PASSWORD})

    assert still_valid_token.status_code == 401
    assert new_login.status_code == 401


# ---------------------------------------------------------------- refresh rotation


async def test_refresh_rotates_the_refresh_token(client: AsyncClient) -> None:
    user = await signed_in(client, "hank@finguard.io")

    status, body = await _refresh(client, user.refresh_token)

    assert status == 200
    assert body["refresh_token"] != user.refresh_token
    me = await client.get(ME, headers=bearer(str(body["access_token"])))
    assert me.status_code == 200


async def test_reusing_a_rotated_token_revokes_the_whole_family(client: AsyncClient) -> None:
    user = await signed_in(client, "ivy@finguard.io")
    _, rotated = await _refresh(client, user.refresh_token)

    reuse_status, reuse_body = await _refresh(client, user.refresh_token)
    successor_status, _ = await _refresh(client, str(rotated["refresh_token"]))

    assert reuse_status == 401
    assert reuse_body["error"]["code"] == "refresh_token_reused"  # type: ignore[index]
    assert successor_status == 401  # the attacker's (or client's) newer token died too


async def test_reuse_does_not_affect_other_logins(client: AsyncClient) -> None:
    user = await signed_in(client, "jack@finguard.io")
    other_device = await login(client, user.email)
    await _refresh(client, user.refresh_token)
    await _refresh(client, user.refresh_token)  # reuse -> revokes only this family

    status, _ = await _refresh(client, other_device["refresh_token"])

    assert status == 200


async def test_concurrent_refreshes_of_one_token_succeed_at_most_once(
    client: AsyncClient,
) -> None:
    user = await signed_in(client, "kate@finguard.io")

    results = await asyncio.gather(*(_refresh(client, user.refresh_token) for _ in range(2)))

    assert sorted(status for status, _ in results) == [200, 401]


async def test_expired_refresh_token_is_rejected(
    client: AsyncClient, resources: AppResources
) -> None:
    user = await signed_in(client, "liam@finguard.io")
    async with resources.engine.begin() as connection:
        await connection.execute(
            text("UPDATE refresh_tokens SET expires_at = now() - interval '1 second'")
        )

    status, body = await _refresh(client, user.refresh_token)

    assert status == 401
    assert body["error"]["code"] == "invalid_token"  # type: ignore[index]


async def test_unknown_refresh_token_is_rejected(client: AsyncClient) -> None:
    status, _ = await _refresh(client, "made-up-token")

    assert status == 401


# ---------------------------------------------------------------- logout


async def test_logout_revokes_the_session(client: AsyncClient) -> None:
    user = await signed_in(client, "mia@finguard.io")

    response = await client.post(LOGOUT, json={"refresh_token": user.refresh_token})
    status, body = await _refresh(client, user.refresh_token)

    assert response.status_code == 204
    assert status == 401
    assert body["error"]["code"] == "invalid_token"  # type: ignore[index]


async def test_logout_with_unknown_token_is_a_no_op(client: AsyncClient) -> None:
    response = await client.post(LOGOUT, json={"refresh_token": "made-up-token"})

    assert response.status_code == 204
