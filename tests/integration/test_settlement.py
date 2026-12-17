"""Resolving FLAGGED transfers (approve = settle, reject = release), as used by reviews."""

import asyncio
import uuid
from collections.abc import Awaitable, Callable
from decimal import Decimal

import pytest
from httpx import AsyncClient
from sqlalchemy import text

from app.core.exceptions import AccountNotActiveError, TransactionNotFlaggedError
from app.core.resources import AppResources
from app.models.transaction import Transaction
from app.repositories.unit_of_work import UnitOfWork
from app.services.settlement import release_held_transaction, settle_held_transaction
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

Resolver = Callable[[UnitOfWork, Transaction], Awaitable[None]]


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
    key: str = "flagged-transfer",
) -> uuid.UUID:
    fraud.score = 60
    response = await post_transfer(client, alice, *accounts, "200", key=key)
    assert response.json()["status"] == "FLAGGED"
    fraud.score = 0
    return uuid.UUID(response.json()["id"])


async def _resolve(resources: AppResources, transaction_id: uuid.UUID, resolver: Resolver) -> None:
    """What the review service does: lock the transaction, resolve, commit."""
    async with resources.session_factory() as session:
        uow = UnitOfWork(session)
        transaction = await uow.transactions.get_for_update(transaction_id)
        assert transaction is not None
        await resolver(uow, transaction)
        await uow.commit()


async def _held(resources: AppResources, account_id: uuid.UUID) -> Decimal:
    held = await scalar(resources, "SELECT held_amount FROM accounts WHERE id = :id", id=account_id)
    assert isinstance(held, Decimal)
    return held


async def _status(resources: AppResources, transaction_id: uuid.UUID) -> str:
    return str(
        await scalar(resources, "SELECT status FROM transactions WHERE id = :id", id=transaction_id)
    )


async def test_settling_moves_the_held_funds(
    client: AsyncClient,
    resources: AppResources,
    alice: LoggedInUser,
    accounts: tuple[uuid.UUID, uuid.UUID],
    fraud: ScriptedFraudEvaluator,
) -> None:
    source, destination = accounts
    transaction_id = await _flag(client, alice, accounts, fraud)

    await _resolve(resources, transaction_id, settle_held_transaction)

    assert await balances(resources, source, destination) == [Decimal(300), Decimal(200)]
    assert await _held(resources, source) == 0
    assert await _status(resources, transaction_id) == "COMPLETED"
    entries = await scalar(
        resources,
        "SELECT count(*) FROM ledger_entries WHERE transaction_id = :id",
        id=transaction_id,
    )
    assert entries == 2
    current = await client.get(f"/api/v1/transfers/{transaction_id}", headers=alice.headers)
    assert current.json()["status"] == "COMPLETED"
    assert current.json()["completed_at"] is not None


async def test_a_retry_still_replays_the_original_flagged_response(
    client: AsyncClient,
    resources: AppResources,
    alice: LoggedInUser,
    accounts: tuple[uuid.UUID, uuid.UUID],
    fraud: ScriptedFraudEvaluator,
) -> None:
    transaction_id = await _flag(client, alice, accounts, fraud)
    await _resolve(resources, transaction_id, settle_held_transaction)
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

    await _resolve(resources, transaction_id, release_held_transaction)

    assert await balances(resources, source, destination) == [Decimal(500), Decimal(0)]
    assert await _held(resources, source) == 0
    assert await _status(resources, transaction_id) == "REJECTED"
    reason = await scalar(
        resources, "SELECT failure_reason FROM transactions WHERE id = :id", id=transaction_id
    )
    assert reason == "REVIEW_REJECTED"


@pytest.mark.parametrize("resolver", [settle_held_transaction, release_held_transaction])
async def test_only_flagged_transfers_can_be_resolved(
    client: AsyncClient,
    resources: AppResources,
    alice: LoggedInUser,
    accounts: tuple[uuid.UUID, uuid.UUID],
    resolver: Resolver,
) -> None:
    completed = await post_transfer(client, alice, *accounts, "10")
    deposit_id = await scalar(
        resources,
        "SELECT id FROM transactions WHERE type = 'DEPOSIT' AND destination_account_id = :id",
        id=accounts[0],
    )

    for transaction_id in (uuid.UUID(completed.json()["id"]), deposit_id):
        with pytest.raises(TransactionNotFlaggedError):
            await _resolve(resources, transaction_id, resolver)


async def test_settling_into_a_frozen_account_fails_but_release_still_works(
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

    with pytest.raises(AccountNotActiveError):
        await _resolve(resources, transaction_id, settle_held_transaction)
    assert await _held(resources, source) == Decimal(200)

    await _resolve(resources, transaction_id, release_held_transaction)
    assert await _held(resources, source) == 0


async def test_concurrent_approve_and_reject_resolve_exactly_once(
    client: AsyncClient,
    resources: AppResources,
    alice: LoggedInUser,
    accounts: tuple[uuid.UUID, uuid.UUID],
    fraud: ScriptedFraudEvaluator,
) -> None:
    source, destination = accounts
    transaction_id = await _flag(client, alice, accounts, fraud)

    results = await asyncio.gather(
        _resolve(resources, transaction_id, settle_held_transaction),
        _resolve(resources, transaction_id, release_held_transaction),
        return_exceptions=True,
    )

    # The transaction row lock serialises the two analysts; the loser sees it resolved.
    errors = [r for r in results if isinstance(r, BaseException)]
    assert len(errors) == 1
    assert isinstance(errors[0], TransactionNotFlaggedError)
    assert await _held(resources, source) == 0
    final = await _status(resources, transaction_id)
    expected = [Decimal(300), Decimal(200)] if final == "COMPLETED" else [Decimal(500), Decimal(0)]
    assert await balances(resources, source, destination) == expected
