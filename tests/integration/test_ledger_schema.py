"""Ledger primitives and database-level guarantees (no HTTP)."""

from decimal import Decimal

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError

from app.core.resources import AppResources
from app.repositories.unit_of_work import UnitOfWork
from tests.integration.helpers import create_customer_account, credit_from_treasury

pytestmark = pytest.mark.usefixtures("healthy_ledger")


async def _execute(resources: AppResources, sql: str, **params: object) -> None:
    async with resources.engine.begin() as connection:
        await connection.execute(text(sql), params)


async def _scalar(resources: AppResources, sql: str, **params: object) -> object:
    async with resources.engine.connect() as connection:
        return await connection.scalar(text(sql), params)


async def test_posting_writes_balanced_entries_with_running_balances(
    resources: AppResources,
) -> None:
    _, account_id = await create_customer_account(resources)
    treasury_id = await credit_from_treasury(resources, account_id, "100.0000")
    await credit_from_treasury(resources, account_id, "25.5000")

    async with resources.engine.connect() as connection:
        rows = (
            await connection.execute(
                text(
                    "SELECT entry_seq, direction, amount, balance_after FROM ledger_entries "
                    "WHERE account_id = :id ORDER BY entry_seq"
                ),
                {"id": account_id},
            )
        ).all()

    assert [tuple(row) for row in rows] == [
        (1, "CREDIT", Decimal("100.0000"), Decimal("100.0000")),
        (2, "CREDIT", Decimal("25.5000"), Decimal("125.5000")),
    ]
    assert await _scalar(
        resources, "SELECT balance FROM accounts WHERE id = :id", id=account_id
    ) == Decimal("125.5000")
    # The treasury is the counterparty, so it is allowed (and expected) to be negative.
    assert await _scalar(
        resources, "SELECT balance FROM accounts WHERE id = :id", id=treasury_id
    ) == Decimal("-125.5000")


async def test_new_account_gets_its_stats_row_in_the_same_transaction(
    resources: AppResources,
) -> None:
    _, account_id = await create_customer_account(resources)

    count = await _scalar(
        resources, "SELECT count(*) FROM account_stats WHERE account_id = :id", id=account_id
    )

    assert count == 1


async def test_lock_helper_returns_accounts_in_ascending_id_order(
    resources: AppResources,
) -> None:
    ids = [(await create_customer_account(resources))[1] for _ in range(5)]

    async with resources.session_factory() as session:
        locked = await UnitOfWork(session).accounts.get_for_update_ordered(list(reversed(ids)))

    assert [account.id for account in locked] == sorted(ids)


# ---------------------------------------------------------------- append-only ledger


@pytest.mark.parametrize(
    "statement",
    ["UPDATE ledger_entries SET amount = 1", "DELETE FROM ledger_entries"],
    ids=["update", "delete"],
)
async def test_ledger_rows_cannot_be_modified_or_deleted(
    resources: AppResources, statement: str
) -> None:
    _, account_id = await create_customer_account(resources)
    await credit_from_treasury(resources, account_id, "10")

    with pytest.raises(DBAPIError, match="append-only"):
        await _execute(resources, statement)


# ---------------------------------------------------------------- account CHECKs


@pytest.mark.parametrize(
    "assignment",
    ["balance = -1", "held_amount = -1", "held_amount = balance + 1"],
)
async def test_customer_accounts_cannot_break_balance_invariants(
    resources: AppResources, assignment: str
) -> None:
    _, account_id = await create_customer_account(resources)

    with pytest.raises(IntegrityError):
        await _execute(
            resources,
            f"UPDATE accounts SET {assignment} WHERE id = :id",  # noqa: S608 - test constants
            id=account_id,
        )


async def test_treasury_may_go_negative_but_not_hold_negative_amounts(
    resources: AppResources,
) -> None:
    _, account_id = await create_customer_account(resources)
    treasury_id = await credit_from_treasury(resources, account_id, "50")

    balance = await _scalar(
        resources, "SELECT balance FROM accounts WHERE id = :id", id=treasury_id
    )
    assert balance == Decimal("-50.0000")
    with pytest.raises(IntegrityError):
        await _execute(
            resources, "UPDATE accounts SET held_amount = -1 WHERE id = :id", id=treasury_id
        )


async def test_only_one_treasury_per_currency(resources: AppResources) -> None:
    await _execute(resources, "INSERT INTO accounts (currency, is_system) VALUES ('USD', true)")

    with pytest.raises(IntegrityError, match="uq_accounts_system_currency"):
        await _execute(resources, "INSERT INTO accounts (currency, is_system) VALUES ('USD', true)")


@pytest.mark.parametrize(
    ("owner", "is_system"),
    [("owner", "true"), ("NULL", "false")],
    ids=["system-with-owner", "customer-without-owner"],
)
async def test_system_flag_and_owner_are_consistent(
    resources: AppResources, owner: str, is_system: str
) -> None:
    user_id, _ = await create_customer_account(resources, "TRY")
    owner_value = ":owner" if owner == "owner" else "NULL"

    with pytest.raises(IntegrityError, match="system_accounts_have_no_owner"):
        await _execute(
            resources,
            f"INSERT INTO accounts (owner_id, currency, is_system) "  # noqa: S608 - test constants
            f"VALUES ({owner_value}, 'EUR', {is_system})",
            owner=user_id,
        )
