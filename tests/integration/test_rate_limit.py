"""Rate limiting against a real Redis, through the API."""

import asyncio
import uuid
from collections import Counter
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager
from decimal import Decimal

import pytest
from httpx import AsyncClient, Response

from app.api.deps import get_clock, get_fraud_evaluator
from app.core.config import Settings
from app.core.resources import AppResources
from app.infra.rate_limit_store import RedisRateLimitStore
from tests.fakes import FakeClock
from tests.integration.conftest import ScriptedFraudEvaluator, app_client
from tests.integration.helpers import (
    PASSWORD,
    balances,
    create_customer_account,
    open_funded_account,
    post_transfer,
    signed_in,
)

ClientFactory = Callable[..., AbstractAsyncContextManager[AsyncClient]]


@pytest.fixture
def limited_client(
    integration_settings: Settings,
    resources: AppResources,
    fraud: ScriptedFraudEvaluator,
    clock: FakeClock,
) -> ClientFactory:
    """An app with the given setting overrides, the test clock and the scripted engine."""
    del resources  # database and Redis are reset after the test

    def build(**overrides: object) -> AbstractAsyncContextManager[AsyncClient]:
        settings = integration_settings.model_copy(update=overrides)
        return app_client(settings, {get_fraud_evaluator: lambda: fraud, get_clock: lambda: clock})

    return build


async def _login(client: AsyncClient, email: str = "nobody@finguard.io") -> Response:
    return await client.post("/api/v1/auth/login", json={"email": email, "password": PASSWORD})


def _limit_headers(response: Response) -> tuple[str | None, str | None, str | None]:
    return (
        response.headers.get("X-RateLimit-Limit"),
        response.headers.get("X-RateLimit-Remaining"),
        response.headers.get("X-RateLimit-Reset"),
    )


# ---------------------------------------------------------------- enforcement and headers


async def test_login_is_limited_per_ip_with_standard_headers(
    limited_client: ClientFactory,
) -> None:
    async with limited_client(rate_limit_login_limit=3) as client:
        responses = [await _login(client) for _ in range(4)]

    assert [r.status_code for r in responses] == [401, 401, 401, 429]
    assert [_limit_headers(r)[:2] for r in responses] == [
        ("3", "2"),
        ("3", "1"),
        ("3", "0"),
        ("3", "0"),
    ]
    rejected = responses[-1]
    assert rejected.json()["error"]["code"] == "rate_limit_exceeded"
    assert rejected.json()["error"]["request_id"] == rejected.headers["X-Request-ID"]
    assert rejected.headers["Retry-After"] == rejected.headers["X-RateLimit-Reset"] == "60"


async def test_the_window_slides_instead_of_resetting(
    limited_client: ClientFactory, clock: FakeClock
) -> None:
    async with limited_client(rate_limit_login_limit=3) as client:
        early = [await _login(client) for _ in range(2)]  # t = 0
        clock.advance(seconds=30)
        await _login(client)  # t = 30 s: the window is now full
        full = await _login(client)
        clock.advance(seconds=31)  # t = 61 s: only the two early requests have left
        after_slide = [await _login(client) for _ in range(3)]

    assert [r.status_code for r in early] == [401, 401]
    assert full.status_code == 429
    assert full.headers["Retry-After"] == "30"  # when the oldest request leaves
    assert [r.status_code for r in after_slide] == [401, 401, 429]


async def test_users_are_limited_independently(limited_client: ClientFactory) -> None:
    async with limited_client(rate_limit_api_limit=2) as client:
        alice = await signed_in(client, "alice@finguard.io")
        bob = await signed_in(client, "bob@finguard.io")
        alice_codes = [
            (await client.get("/api/v1/users/me", headers=alice.headers)).status_code
            for _ in range(3)
        ]
        bob_codes = [
            (await client.get("/api/v1/users/me", headers=bob.headers)).status_code
            for _ in range(2)
        ]

    assert alice_codes == [200, 200, 429]
    assert bob_codes == [200, 200]


async def test_routes_without_a_policy_carry_no_limit_headers(
    limited_client: ClientFactory,
) -> None:
    async with limited_client() as client:
        response = await client.get("/api/v1/health/live")

    assert _limit_headers(response) == (None, None, None)


async def test_concurrent_requests_never_exceed_the_limit(limited_client: ClientFactory) -> None:
    async with limited_client(rate_limit_api_limit=5) as client:
        alice = await signed_in(client, "alice@finguard.io")
        async with asyncio.timeout(30):
            responses = await asyncio.gather(
                *(client.get("/api/v1/users/me", headers=alice.headers) for _ in range(25))
            )

    assert Counter(r.status_code for r in responses) == {200: 5, 429: 20}


async def test_the_sliding_window_is_atomic_under_concurrency(resources: AppResources) -> None:
    store = RedisRateLimitStore(resources.redis)

    async def hit() -> bool:
        state = await store.hit(
            "rl:test:atomic", now_ms=1_000, window_ms=60_000, limit=10, member=uuid.uuid4().hex
        )
        return state.allowed

    results = await asyncio.gather(*(hit() for _ in range(100)))

    assert results.count(True) == 10
    assert await resources.redis.zcard("rl:test:atomic") == 10


# ---------------------------------------------------------------- interaction with idempotency


async def test_a_rejected_transfer_does_not_consume_its_idempotency_key(
    limited_client: ClientFactory, resources: AppResources, clock: FakeClock
) -> None:
    async with limited_client(rate_limit_transfer_limit=1) as client:
        alice = await signed_in(client, "alice@finguard.io")
        source = await open_funded_account(client, resources, alice, "100")
        _, destination = await create_customer_account(resources, "TRY")

        first = await post_transfer(client, alice, source, destination, "10", key="first-key")
        limited = await post_transfer(client, alice, source, destination, "10", key="retried-key")
        clock.advance(seconds=61)
        retried = await post_transfer(client, alice, source, destination, "10", key="retried-key")
        clock.advance(seconds=61)
        replayed = await post_transfer(client, alice, source, destination, "10", key="retried-key")

    assert (first.status_code, limited.status_code) == (201, 429)
    assert limited.json()["error"]["code"] == "rate_limit_exceeded"
    assert retried.status_code == 201
    assert "Idempotent-Replayed" not in retried.headers  # processed, not replayed
    assert replayed.headers["Idempotent-Replayed"] == "true"
    assert replayed.json() == retried.json()
    assert await balances(resources, source, destination) == [Decimal(80), Decimal(20)]


# ---------------------------------------------------------------- Redis outage


@pytest.fixture
async def client_without_redis(
    integration_settings: Settings, resources: AppResources
) -> AsyncIterator[AsyncClient]:
    del resources
    settings = integration_settings.model_copy(
        update={
            "redis_port": 1,
            "redis_socket_timeout_seconds": 0.2,
            "rate_limit_login_limit": 1,
            "rate_limit_api_limit": 1,
        }
    )
    async with app_client(settings) as client:
        yield client


async def test_requests_pass_when_redis_is_down(client_without_redis: AsyncClient) -> None:
    client = client_without_redis
    alice = await signed_in(client, "alice@finguard.io")  # one login already
    logins = [await _login(client, "alice@finguard.io") for _ in range(2)]
    reads = [await client.get("/api/v1/users/me", headers=alice.headers) for _ in range(2)]

    assert [r.status_code for r in logins] == [200, 200]  # over the limit of 1, not 429
    assert [r.status_code for r in reads] == [200, 200]
    assert _limit_headers(reads[0]) == (None, None, None)
