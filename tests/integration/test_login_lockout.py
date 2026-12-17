"""Failed-login lockout against a real Redis, through the API."""

from collections.abc import AsyncIterator

import pytest
from httpx import AsyncClient, Response

from app.core.config import Settings
from app.core.resources import AppResources
from tests.integration.conftest import app_client
from tests.integration.helpers import PASSWORD, register

LOGIN = "/api/v1/auth/login"
WRONG = "not the right password"


@pytest.fixture
async def client(
    integration_settings: Settings, resources: AppResources
) -> AsyncIterator[AsyncClient]:
    """Threshold 3; requests from 127.0.0.1 are treated as coming through a proxy."""
    del resources
    settings = integration_settings.model_copy(
        update={"login_lockout_threshold": 3, "trusted_proxies": "127.0.0.1/32"}
    )
    async with app_client(settings) as client:
        yield client


async def _login(
    client: AsyncClient, email: str, password: str, ip: str = "198.51.100.1"
) -> Response:
    return await client.post(
        LOGIN, json={"email": email, "password": password}, headers={"X-Forwarded-For": ip}
    )


def _comparable(response: Response) -> tuple[int, str, str, str]:
    error = response.json()["error"]
    return response.status_code, error["code"], error["message"], response.headers["Retry-After"]


async def test_repeated_failures_lock_out_even_the_correct_password(client: AsyncClient) -> None:
    await register(client, "alice@finguard.io")

    failures = [(await _login(client, "alice@finguard.io", WRONG)).status_code for _ in range(3)]
    locked = await _login(client, "alice@finguard.io", PASSWORD)

    assert failures == [401, 401, 401]
    assert locked.status_code == 429
    assert locked.json()["error"]["code"] == "too_many_login_attempts"
    assert 1 <= int(locked.headers["Retry-After"]) <= 900


async def test_lockout_looks_the_same_for_unknown_emails(client: AsyncClient) -> None:
    await register(client, "alice@finguard.io")
    for email in ("alice@finguard.io", "ghost@finguard.io"):
        for _ in range(3):
            await _login(client, email, WRONG)

    known = await _login(client, "alice@finguard.io", WRONG)
    unknown = await _login(client, "ghost@finguard.io", WRONG)

    assert _comparable(known) == _comparable(unknown)


async def test_lockout_is_per_email_and_ip(client: AsyncClient) -> None:
    await register(client, "alice@finguard.io")
    await register(client, "bob@finguard.io")
    for _ in range(3):
        await _login(client, "alice@finguard.io", WRONG, ip="198.51.100.1")

    other_ip = await _login(client, "alice@finguard.io", PASSWORD, ip="198.51.100.2")
    other_user = await _login(client, "bob@finguard.io", PASSWORD, ip="198.51.100.1")

    assert (other_ip.status_code, other_user.status_code) == (200, 200)


async def test_a_successful_login_resets_the_counter(client: AsyncClient) -> None:
    await register(client, "alice@finguard.io")
    for _ in range(2):
        await _login(client, "alice@finguard.io", WRONG)
    assert (await _login(client, "alice@finguard.io", PASSWORD)).status_code == 200

    after_reset = [(await _login(client, "alice@finguard.io", WRONG)).status_code for _ in range(3)]

    assert after_reset == [401, 401, 401]


async def test_the_client_cannot_escape_by_spoofing_x_forwarded_for(
    integration_settings: Settings, resources: AppResources
) -> None:
    """Without a trusted proxy the header is ignored: every attempt counts for the peer."""
    del resources
    settings = integration_settings.model_copy(update={"login_lockout_threshold": 2})
    async with app_client(settings) as client:
        await register(client, "alice@finguard.io")
        for ip in ("198.51.100.1", "198.51.100.2"):
            await _login(client, "alice@finguard.io", WRONG, ip=ip)
        locked = await _login(client, "alice@finguard.io", PASSWORD, ip="198.51.100.3")

    assert locked.status_code == 429


async def test_login_works_when_redis_is_down(
    integration_settings: Settings, resources: AppResources
) -> None:
    del resources
    settings = integration_settings.model_copy(
        update={
            "login_lockout_threshold": 1,
            "redis_port": 1,
            "redis_socket_timeout_seconds": 0.2,
        }
    )
    async with app_client(settings) as client:
        await register(client, "alice@finguard.io")
        await _login(client, "alice@finguard.io", WRONG)
        response = await _login(client, "alice@finguard.io", PASSWORD)

    assert response.status_code == 200
