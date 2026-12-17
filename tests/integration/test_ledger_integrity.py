"""The reconciliation service detects every kind of corruption it claims to detect.

No `healthy_ledger` guard here: these tests corrupt the books on purpose.
"""

import uuid
from decimal import Decimal

from sqlalchemy import text

from app.core.resources import AppResources
from app.repositories.unit_of_work import UnitOfWork
from app.services.ledger_integrity import DiscrepancyKind, LedgerIntegrityService
from tests.integration.helpers import create_customer_account, credit_from_treasury, verify_ledger


async def _corrupt(resources: AppResources, sql: str, **params: object) -> None:
    """Tamper like an attacker with DB access would; bypasses the append-only trigger."""
    async with resources.engine.begin() as connection:
        await connection.execute(text("ALTER TABLE ledger_entries DISABLE TRIGGER USER"))
        await connection.execute(text(sql), params)
        await connection.execute(text("ALTER TABLE ledger_entries ENABLE TRIGGER USER"))


async def test_consistent_books_have_no_discrepancies(resources: AppResources) -> None:
    for _ in range(3):
        _, account_id = await create_customer_account(resources)
        await credit_from_treasury(resources, account_id, "10.0001")

    assert await verify_ledger(resources) == []


async def test_detects_a_tampered_cached_balance(resources: AppResources) -> None:
    _, account_id = await create_customer_account(resources)
    await credit_from_treasury(resources, account_id, "100")
    await _corrupt(
        resources, "UPDATE accounts SET balance = balance + 1 WHERE id = :id", id=account_id
    )

    found = {(d.kind, d.subject_id): d for d in await verify_ledger(resources)}

    mismatch = found[(DiscrepancyKind.BALANCE_MISMATCH, account_id)]
    assert (mismatch.expected, mismatch.actual) == (Decimal("100.0000"), Decimal("101.0000"))
    global_sum = found[(DiscrepancyKind.GLOBAL_SUM_NONZERO, None)]
    assert global_sum.actual == Decimal("1.0000")


async def test_detects_a_tampered_ledger_amount(resources: AppResources) -> None:
    _, account_id = await create_customer_account(resources)
    await credit_from_treasury(resources, account_id, "100")
    await _corrupt(
        resources, "UPDATE ledger_entries SET amount = 90 WHERE account_id = :id", id=account_id
    )

    kinds = {d.kind for d in await verify_ledger(resources)}

    assert {
        DiscrepancyKind.BALANCE_MISMATCH,
        DiscrepancyKind.UNBALANCED_TRANSACTION,
        DiscrepancyKind.BROKEN_CHAIN,
    } <= kinds


async def test_detects_a_deleted_ledger_entry(resources: AppResources) -> None:
    _, account_id = await create_customer_account(resources)
    for amount in ("1", "2", "3"):
        await credit_from_treasury(resources, account_id, amount)
    await _corrupt(
        resources,
        "DELETE FROM ledger_entries WHERE account_id = :id AND entry_seq = 2",
        id=account_id,
    )

    kinds = {d.kind for d in await verify_ledger(resources)}

    assert DiscrepancyKind.BROKEN_CHAIN in kinds  # seq gap + running balance mismatch
    assert DiscrepancyKind.UNBALANCED_TRANSACTION in kinds  # orphaned treasury leg


async def test_verify_account_only_reports_that_account(resources: AppResources) -> None:
    _, healthy = await create_customer_account(resources)
    _, broken = await create_customer_account(resources)
    for account_id in (healthy, broken):
        await credit_from_treasury(resources, account_id, "5")
    await _corrupt(resources, "UPDATE accounts SET balance = 0 WHERE id = :id", id=broken)

    async with resources.session_factory() as session:
        service = LedgerIntegrityService(UnitOfWork(session))
        healthy_result = await service.verify_account(healthy)
        broken_result = await service.verify_account(broken)
        unknown_result = await service.verify_account(uuid.uuid4())

    assert healthy_result == unknown_result == []
    assert [d.kind for d in broken_result] == [DiscrepancyKind.BALANCE_MISMATCH]


async def test_detects_a_hold_without_a_flagged_transfer(resources: AppResources) -> None:
    _, account_id = await create_customer_account(resources)
    await credit_from_treasury(resources, account_id, "10")
    await _corrupt(resources, "UPDATE accounts SET held_amount = 3 WHERE id = :id", id=account_id)

    [discrepancy] = await verify_ledger(resources)

    assert (discrepancy.kind, discrepancy.subject_id) == (
        DiscrepancyKind.HELD_MISMATCH,
        account_id,
    )
    assert (discrepancy.expected, discrepancy.actual) == (Decimal(0), Decimal("3.0000"))
