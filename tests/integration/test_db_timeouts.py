"""Lock and statement timeouts become a clean 503 with Retry-After."""

import asyncio
import uuid
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager
from decimal import Decimal
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import text

from app.api.deps import get_clock, get_fraud_evaluator
from app.core.config import Settings
from app.core.resources import AppResources
from app.repositories.user import UserRepository
from tests.fakes import FakeClock
from tests.integration.conftest import ScriptedFraudEvaluator, app_client
from tests.integration.helpers import (
    balances,
    create_customer_account,
    open_funded_account,
    post_transfer,
    signed_in,
)

pytestmark = pytest.mark.usefixtures("healthy_ledger")

ClientFactory = Callable[..., AbstractAsyncContextManager[AsyncClient]]


@pytest.fixture
def client_with(
    integration_settings: Settings,
    resources: AppResources,
    fraud: ScriptedFraudEvaluator,
    clock: FakeClock,
) -> ClientFactory:
    del resources

    def build(**overrides: object) -> AbstractAsyncContextManager[AsyncClient]:
        settings = integration_settings.model_copy(update=overrides)
        return app_client(settings, {get_fraud_evaluator: lambda: fraud, get_clock: lambda: clock})

    return build


@pytest.fixture
async def row_lock(resources: AppResources) -> AsyncIterator[Callable[[uuid.UUID], Any]]:
    """Holds FOR UPDATE on an account from another connection until the test releases it."""
    connection = await resources.engine.connect()
    transaction = await connection.begin()

    async def lock(account_id: uuid.UUID) -> None:
        await connection.execute(
            text("SELECT id FROM accounts WHERE id = :id FOR UPDATE"), {"id": account_id}
        )

    try:
        yield lock
    finally:
        await transaction.rollback()
        await connection.close()


async def test_a_lock_timeout_is_a_503_and_the_idempotency_key_stays_usable(
    client_with: ClientFactory,
    resources: AppResources,
    row_lock: Callable[[uuid.UUID], Any],
) -> None:
    async with client_with(db_lock_timeout_ms=200, db_busy_retry_after_seconds=2) as client:
        alice = await signed_in(client, "alice@finguard.io")
        source = await open_funded_account(client, resources, alice, "100")
        _, destination = await create_customer_account(resources, "TRY")
        await row_lock(source)

        started = asyncio.get_running_loop().time()
        busy = await post_transfer(client, alice, source, destination, "10", key="busy-key")
        waited = asyncio.get_running_loop().time() - started

    assert busy.status_code == 503
    assert busy.headers["Retry-After"] == "2"
    error = busy.json()["error"]
    assert (error["code"], error["request_id"]) == ("lock_timeout", busy.headers["X-Request-ID"])
    assert waited < 2  # the lock wait was cut off, not the client's patience
    assert await balances(resources, source, destination) == [Decimal(100), Decimal(0)]


async def test_the_same_key_succeeds_once_the_lock_is_gone(
    client_with: ClientFactory, resources: AppResources
) -> None:
    async with client_with(db_lock_timeout_ms=200) as client:
        alice = await signed_in(client, "alice@finguard.io")
        source = await open_funded_account(client, resources, alice, "100")
        _, destination = await create_customer_account(resources, "TRY")
        async with resources.engine.connect() as connection, connection.begin():
            await connection.execute(
                text("SELECT id FROM accounts WHERE id = :id FOR UPDATE"), {"id": source}
            )
            busy = await post_transfer(client, alice, source, destination, "10", key="retry-key")
        retried = await post_transfer(client, alice, source, destination, "10", key="retry-key")
        replayed = await post_transfer(client, alice, source, destination, "10", key="retry-key")

    assert busy.status_code == 503
    assert retried.status_code == 201
    assert "Idempotent-Replayed" not in retried.headers
    assert replayed.headers["Idempotent-Replayed"] == "true"
    assert await balances(resources, source, destination) == [Decimal(90), Decimal(10)]


async def test_a_statement_timeout_is_a_503(
    client_with: ClientFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with client_with(db_statement_timeout_ms=100) as client:
        alice = await signed_in(client, "alice@finguard.io")
        original = UserRepository.get

        async def slow_get(self: UserRepository, user_id: uuid.UUID) -> Any:
            await self._session.execute(text("SELECT pg_sleep(1)"))
            return await original(self, user_id)

        monkeypatch.setattr(UserRepository, "get", slow_get)
        response = await client.get("/api/v1/users/me", headers=alice.headers)

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "statement_timeout"
    assert response.headers["Retry-After"] == "1"


async def test_other_database_errors_stay_internal_errors(
    client_with: ClientFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with client_with() as client:
        alice = await signed_in(client, "alice@finguard.io")

        async def broken_get(self: UserRepository, user_id: uuid.UUID) -> Any:
            del user_id
            await self._session.execute(text("SELECT 1/0"))

        monkeypatch.setattr(UserRepository, "get", broken_get)
        response = await client.get("/api/v1/users/me", headers=alice.headers)

    assert response.status_code == 500
    assert response.json()["error"]["code"] == "internal_error"
    assert "division" not in response.text
