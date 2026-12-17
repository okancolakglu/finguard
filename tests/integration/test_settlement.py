"""Settlement primitives behind the analyst review (approve = settle, reject = release)."""

import uuid
from datetime import UTC, datetime
from decimal import Decimal

import pytest
from httpx import AsyncClient
from sqlalchemy import text

from app.core.exceptions import (
    SettlementBlockedError,
    TransactionNotReviewableError,
    TransferNotFoundError,
)
from app.core.resources import AppResources
from app.repositories.unit_of_work import UnitOfWork
from app.services.settlement import (
    lock_transfer,
    release_held_transaction,
    settle_held_transaction,
)
from tests.integration.conftest import ScriptedFraudEvaluator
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

NOW = datetime(2026, 12, 17, 12, 0, tzinfo=UTC)


@pytest.fixture
async def alice(client: AsyncClient) -> LoggedInUser:
    return await signed_in(client, "alice@finguard.io")


@pytest.fixture
async def accounts(
    client: AsyncClient, resources: AppResources, alice: LoggedInUser
) -> tuple[uuid.UUID, uuid.UUID]:
    source = await open_funded_account(client, resources, alice, "500")
    _, destination = await create_customer_account(resources, "TRY")
    return source, destination


async def _flag(
    client: AsyncClient,
    alice: LoggedInUser,
    accounts: tuple[uuid.UUID, uuid.UUID],
    fraud: ScriptedFraudEvaluator,
) -> uuid.UUID:
    fraud.score = 60
    response = await post_transfer(client, alice, *accounts, "200", key="flagged-transfer")
    assert response.json()["status"] == "FLAGGED"
    fraud.score = 0
    return uuid.UUID(response.json()["id"])


async def _settle(resources: AppResources, transaction_id: uuid.UUID) -> None:
    async with resources.session_factory() as session:
        uow = UnitOfWork(session)
        await settle_held_transaction(uow, await lock_transfer(uow, transaction_id), NOW)
        await uow.commit()


async def _release(resources: AppResources, transaction_id: uuid.UUID) -> None:
    async with resources.session_factory() as session:
        uow = UnitOfWork(session)
        release_held_transaction(await lock_transfer(uow, transaction_id))
        await uow.commit()


async def _held(resources: AppResources, account_id: uuid.UUID) -> Decimal:
    held = await scalar(resources, "SELECT held_amount FROM accounts WHERE id = :id", id=account_id)
    assert isinstance(held, Decimal)
    return held


async def test_settling_moves_the_held_funds_and_updates_stats(
    client: AsyncClient,
    resources: AppResources,
    alice: LoggedInUser,
    accounts: tuple[uuid.UUID, uuid.UUID],
    fraud: ScriptedFraudEvaluator,
) -> None:
    source, destination = accounts
    transaction_id = await _flag(client, alice, accounts, fraud)

    await _settle(resources, transaction_id)

    assert await balances(resources, source, destination) == [Decimal(300), Decimal(200)]
    assert await _held(resources, source) == 0
    row = await scalar(
        resources,
        "SELECT concat_ws('|', status, (completed_at = :now)::text) "
        "FROM transactions WHERE id = :id",
        id=transaction_id,
        now=NOW,
    )
    assert row == "COMPLETED|true"
    stats = await scalar(
        resources,
        "SELECT concat_ws('|', tx_count, round(mean_amount, 4)) FROM account_stats "
        "WHERE account_id = :id",
        id=source,
    )
    assert stats == "1|200.0000"


async def test_a_retry_still_replays_the_original_flagged_response(
    client: AsyncClient,
    resources: AppResources,
    alice: LoggedInUser,
    accounts: tuple[uuid.UUID, uuid.UUID],
    fraud: ScriptedFraudEvaluator,
) -> None:
    transaction_id = await _flag(client, alice, accounts, fraud)
    await _settle(resources, transaction_id)
    await resources.redis.flushall()  # force the database replay path

    retry = await post_transfer(client, alice, *accounts, "200", key="flagged-transfer")

    # Idempotency replays what the client was told then, not the current state.
    assert retry.headers["Idempotent-Replayed"] == "true"
    assert retry.json()["status"] == "FLAGGED"


async def test_releasing_returns_the_funds_and_moves_nothing(
    client: AsyncClient,
    resources: AppResources,
    alice: LoggedInUser,
    accounts: tuple[uuid.UUID, uuid.UUID],
    fraud: ScriptedFraudEvaluator,
) -> None:
    source, destination = accounts
    transaction_id = await _flag(client, alice, accounts, fraud)

    await _release(resources, transaction_id)

    assert await balances(resources, source, destination) == [Decimal(500), Decimal(0)]
    assert await _held(resources, source) == 0
    row = await scalar(
        resources,
        "SELECT concat_ws('|', status, failure_reason) FROM transactions WHERE id = :id",
        id=transaction_id,
    )
    assert row == "REJECTED|REVIEW_REJECTED"


async def test_only_flagged_transfers_can_be_resolved(
    client: AsyncClient,
    resources: AppResources,
    alice: LoggedInUser,
    accounts: tuple[uuid.UUID, uuid.UUID],
) -> None:
    completed = await post_transfer(client, alice, *accounts, "10")
    deposit_id = await scalar(
        resources, "SELECT id FROM transactions WHERE type = 'DEPOSIT' LIMIT 1"
    )

    with pytest.raises(TransactionNotReviewableError):
        await _settle(resources, uuid.UUID(completed.json()["id"]))
    with pytest.raises(TransactionNotReviewableError):
        await _release(resources, uuid.UUID(completed.json()["id"]))
    for missing in (deposit_id, uuid.uuid4()):
        with pytest.raises(TransferNotFoundError):
            await _settle(resources, missing)


async def test_settling_into_a_frozen_account_is_blocked_but_release_works(
    client: AsyncClient,
    resources: AppResources,
    alice: LoggedInUser,
    accounts: tuple[uuid.UUID, uuid.UUID],
    fraud: ScriptedFraudEvaluator,
) -> None:
    source, destination = accounts
    transaction_id = await _flag(client, alice, accounts, fraud)
    async with resources.engine.begin() as connection:
        await connection.execute(
            text("UPDATE accounts SET status = 'FROZEN' WHERE id = :id"), {"id": destination}
        )

    with pytest.raises(SettlementBlockedError):
        await _settle(resources, transaction_id)
    assert await _held(resources, source) == Decimal(200)

    await _release(resources, transaction_id)
    assert await _held(resources, source) == 0
