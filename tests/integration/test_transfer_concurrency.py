"""Race conditions against real Postgres and Redis (ADR-0013, ADR-0014).

Requests run truly concurrently: ``asyncio.gather`` over the ASGI app, each request on
its own pooled database connection. No test sleeps to "let things settle"; every
assertion holds for any interleaving the scheduler and the database choose.
"""

import asyncio
import uuid
from collections import Counter
from collections.abc import AsyncIterator, Coroutine
from decimal import Decimal
from typing import Any

import pytest
from httpx import AsyncClient, Response
from sqlalchemy import text

from app.core.config import Settings
from app.core.resources import AppResources
from app.services.transfers import TransferCommand
from tests.integration.conftest import app_client
from tests.integration.helpers import (
    LoggedInUser,
    balances,
    create_customer_account,
    open_funded_account,
    post_transfer,
    scalar,
    signed_in,
)

pytestmark = pytest.mark.usefixtures("healthy_ledger")

# Generous upper bound: a deadlock or lock-wait cycle would hang far longer than this.
DEADLINE_SECONDS = 60
REPLAYED = "Idempotent-Replayed"


async def _gather(*requests: Coroutine[Any, Any, Response]) -> list[Response]:
    async with asyncio.timeout(DEADLINE_SECONDS):
        return list(await asyncio.gather(*requests))


async def _transfer_count(resources: AppResources, key: str | None = None) -> int:
    if key is None:
        return int(
            await scalar(resources, "SELECT count(*) FROM transactions WHERE type = 'TRANSFER'")
        )
    return int(
        await scalar(
            resources, "SELECT count(*) FROM transactions WHERE idempotency_key = :key", key=key
        )
    )


@pytest.fixture
async def alice(client: AsyncClient) -> LoggedInUser:
    return await signed_in(client, "alice@finguard.io")


@pytest.fixture
async def destination(resources: AppResources) -> uuid.UUID:
    _, account_id = await create_customer_account(resources, "TRY")
    return account_id


def _assert_single_execution(responses: list[Response]) -> Response:
    """Exactly one response did the work; every other one replayed it or was told to wait."""
    assert set(Counter(r.status_code for r in responses)) <= {201, 409}, [r.text for r in responses]
    created = [r for r in responses if r.status_code == 201]
    originals = [r for r in created if REPLAYED not in r.headers]
    assert len(originals) == 1
    assert all(r.content == originals[0].content for r in created)
    for conflict in (r for r in responses if r.status_code == 409):
        assert conflict.json()["error"]["code"] == "idempotency_key_in_use"
        assert int(conflict.headers["Retry-After"]) >= 1
    return originals[0]


# ---------------------------------------------------------------- same key, concurrently


async def test_same_key_thirty_times_concurrently_moves_money_once(
    client: AsyncClient, resources: AppResources, alice: LoggedInUser, destination: uuid.UUID
) -> None:
    source = await open_funded_account(client, resources, alice, "1000")

    responses = await _gather(
        *(
            post_transfer(client, alice, source, destination, "100", key="same-key-x30")
            for _ in range(30)
        )
    )

    _assert_single_execution(responses)
    assert await _transfer_count(resources, "same-key-x30") == 1
    assert await balances(resources, source, destination) == [Decimal(900), Decimal(100)]


async def test_same_key_with_different_payload_concurrently_never_executes_twice(
    client: AsyncClient, resources: AppResources, alice: LoggedInUser, destination: uuid.UUID
) -> None:
    source = await open_funded_account(client, resources, alice, "1000")

    responses = await _gather(
        *(
            post_transfer(client, alice, source, destination, f"{n}", key="mixed-payload")
            for n in range(1, 11)
        )
    )

    statuses = Counter(r.status_code for r in responses)
    assert statuses[201] == 1
    assert set(statuses) <= {201, 409, 422}
    assert await _transfer_count(resources, "mixed-payload") == 1


# ---------------------------------------------------------------- draining one account


async def test_fifty_concurrent_transfers_cannot_overdraw(
    client: AsyncClient, resources: AppResources, alice: LoggedInUser, destination: uuid.UUID
) -> None:
    source = await open_funded_account(client, resources, alice, "100")

    responses = await _gather(
        *(post_transfer(client, alice, source, destination, "7") for _ in range(50))
    )

    statuses = Counter(r.status_code for r in responses)
    assert statuses == {201: 14, 422: 36}  # floor(100 / 7) = 14 fit
    assert all(
        r.json()["error"]["code"] == "insufficient_funds" for r in responses if r.status_code == 422
    )
    moved = Decimal(7) * statuses[201]
    assert await balances(resources, source, destination) == [Decimal(100) - moved, moved]
    assert await _transfer_count(resources) == statuses[201]


# ---------------------------------------------------------------- opposite directions


async def test_opposite_direction_transfers_do_not_deadlock(
    client: AsyncClient, resources: AppResources, alice: LoggedInUser
) -> None:
    bob = await signed_in(client, "bob@finguard.io")
    account_a = await open_funded_account(client, resources, alice, "1000")
    account_b = await open_funded_account(client, resources, bob, "1000")
    a_to_b = [post_transfer(client, alice, account_a, account_b, "1") for _ in range(100)]
    b_to_a = [post_transfer(client, bob, account_b, account_a, "1") for _ in range(100)]
    interleaved = [request for pair in zip(a_to_b, b_to_a, strict=True) for request in pair]

    responses = await _gather(*interleaved)

    # A deadlock would surface as a 500 (Postgres aborts one victim) or as the timeout.
    assert Counter(r.status_code for r in responses) == {201: 200}
    assert await balances(resources, account_a, account_b) == [Decimal(1000), Decimal(1000)]
    assert await _transfer_count(resources) == 200


# ---------------------------------------------------------------- Redis loses its memory


async def test_flushed_redis_cannot_cause_a_second_execution(
    client: AsyncClient, resources: AppResources, alice: LoggedInUser, destination: uuid.UUID
) -> None:
    source = await open_funded_account(client, resources, alice, "1000")
    first = await post_transfer(client, alice, source, destination, "250", key="flush-me-key")
    assert first.status_code == 201

    await resources.redis.flushall()
    retries = await _gather(
        *(
            post_transfer(client, alice, source, destination, "250", key="flush-me-key")
            for _ in range(10)
        )
    )
    different = await post_transfer(client, alice, source, destination, "251", key="flush-me-key")

    # Redis works again, so concurrent retries meet the in-flight lock (409); whichever
    # retry got through found no cached response and was answered by the database.
    assert set(Counter(r.status_code for r in retries)) <= {201, 409}
    replays = [r for r in retries if r.status_code == 201]
    assert replays
    assert all(r.headers[REPLAYED] == "true" and r.content == first.content for r in replays)
    assert different.status_code == 422
    assert different.json()["error"]["code"] == "idempotency_key_reused"
    assert await _transfer_count(resources, "flush-me-key") == 1
    assert await balances(resources, source, destination) == [Decimal(750), Decimal(250)]


@pytest.fixture
async def client_without_redis(
    integration_settings: Settings, resources: AppResources
) -> AsyncIterator[AsyncClient]:
    """The app wired to a Redis address where nothing listens (connection refused)."""
    del resources  # cleanup only
    dead_redis = integration_settings.model_copy(update={"redis_port": 1})
    async with app_client(dead_redis) as client:
        yield client


async def test_without_redis_the_database_still_guarantees_one_execution(
    client_without_redis: AsyncClient, resources: AppResources, destination: uuid.UUID
) -> None:
    client = client_without_redis
    alice = await signed_in(client, "alice@finguard.io")
    source = await open_funded_account(client, resources, alice, "1000")

    responses = await _gather(
        *(
            post_transfer(client, alice, source, destination, "100", key="no-redis-key")
            for _ in range(30)
        )
    )

    # No in-flight lock exists, so nobody gets 409: duplicates queue on the row locks or
    # the unique constraint and then replay the winner's stored response.
    original = _assert_single_execution(responses)
    assert all(r.status_code == 201 for r in responses)
    assert original.json()["status"] == "COMPLETED"
    assert await _transfer_count(resources, "no-redis-key") == 1
    assert await balances(resources, source, destination) == [Decimal(900), Decimal(100)]


# ---------------------------------------------------------------- the last line of defence


async def _wait_until_a_query_waits_on_a_lock(resources: AppResources) -> None:
    """Block until some backend is waiting on a row/transaction lock (observed, not slept)."""
    query = (
        "SELECT count(*) FROM pg_stat_activity "
        "WHERE datname = current_database() AND wait_event_type = 'Lock'"
    )
    async with asyncio.timeout(10):
        # Polling the database is the only way to observe it; no Event can signal this.
        while not await scalar(resources, query):  # noqa: ASYNC110
            await asyncio.sleep(0.01)


@pytest.mark.parametrize("same_payload", [True, False])
async def test_unique_constraint_stops_a_duplicate_that_got_past_every_other_check(
    client: AsyncClient,
    resources: AppResources,
    alice: LoggedInUser,
    destination: uuid.UUID,
    *,
    same_payload: bool,
) -> None:
    """The winner's row is inserted but not committed: the duplicate finds nothing in Redis
    (no record) nor in the database (invisible), passes validation, and its INSERT then
    blocks on the unique index. When the winner commits, only the constraint can stop it.

    The winner row points at two unrelated accounts: its foreign-key checks take KEY SHARE
    locks on the rows it references, which would otherwise make the duplicate wait at
    ``FOR UPDATE`` (and be caught by the post-lock lookup) instead of at the index.
    """
    source = await open_funded_account(client, resources, alice, "100")
    _, other_source = await create_customer_account(resources, "TRY")
    _, other_destination = await create_customer_account(resources, "TRY")
    amount = "10" if same_payload else "11"
    winner_hash = TransferCommand(
        "slipped-past-key", source, destination, Decimal(10)
    ).fingerprint()

    async with resources.engine.connect() as winner:
        await winner.execute(
            text(
                "INSERT INTO transactions (id, type, status, amount, currency, source_account_id,"
                " destination_account_id, initiated_by, idempotency_key, request_hash,"
                " response_status, response_body, failure_reason) VALUES (gen_random_uuid(),"
                " 'TRANSFER', 'REJECTED', 10, 'TRY', :source, :destination, :user,"
                " 'slipped-past-key', :hash, 201, '{\"winner\": true}', 'FRAUD_REJECTED')"
            ),
            {
                "source": other_source,
                "destination": other_destination,
                "user": alice.id,
                "hash": winner_hash,
            },
        )
        duplicate = asyncio.create_task(
            post_transfer(client, alice, source, destination, amount, key="slipped-past-key")
        )
        await _wait_until_a_query_waits_on_a_lock(resources)
        await winner.commit()

    response = await duplicate
    if same_payload:
        assert response.status_code == 201
        assert response.headers[REPLAYED] == "true"
        assert response.json() == {"winner": True}
    else:
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "idempotency_key_reused"
    assert await _transfer_count(resources, "slipped-past-key") == 1
    assert await balances(resources, source, destination) == [Decimal(100), Decimal(0)]
