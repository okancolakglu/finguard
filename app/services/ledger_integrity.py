"""Reconciliation: prove that balances, transactions and the ledger agree (ADR-0010)."""

import uuid
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum

import structlog

from app.db.types import ZERO
from app.repositories.ledger import Mismatch
from app.repositories.unit_of_work import UnitOfWork

logger = structlog.get_logger(__name__)


class DiscrepancyKind(StrEnum):
    # accounts.balance != SUM(credits) - SUM(debits) of the account
    BALANCE_MISMATCH = "BALANCE_MISMATCH"
    # the entries of one transaction do not sum to zero
    UNBALANCED_TRANSACTION = "UNBALANCED_TRANSACTION"
    # balance_after is not the running sum, or entry_seq has a gap
    BROKEN_CHAIN = "BROKEN_CHAIN"
    # held_amount != sum of the account's FLAGGED transfers awaiting review
    HELD_MISMATCH = "HELD_MISMATCH"
    # the sum of all balances (treasury included) is not zero
    GLOBAL_SUM_NONZERO = "GLOBAL_SUM_NONZERO"


@dataclass(frozen=True, slots=True)
class Discrepancy:
    kind: DiscrepancyKind
    subject_id: uuid.UUID | None  # account, transaction or entry id; None for global
    expected: Decimal
    actual: Decimal


def _from(kind: DiscrepancyKind, mismatches: list[Mismatch]) -> list[Discrepancy]:
    return [Discrepancy(kind, m.subject_id, m.expected, m.actual) for m in mismatches]


class LedgerIntegrityService:
    """Read-only. An empty result means the books are consistent."""

    def __init__(self, uow: UnitOfWork) -> None:
        self._uow = uow

    async def verify_account(self, account_id: uuid.UUID) -> list[Discrepancy]:
        return await self._per_account_checks(account_id)

    async def verify_all(self) -> list[Discrepancy]:
        discrepancies = await self._per_account_checks(None)
        total = await self._uow.accounts.total_balance()
        if total != ZERO:
            discrepancies.append(Discrepancy(DiscrepancyKind.GLOBAL_SUM_NONZERO, None, ZERO, total))
        if discrepancies:
            logger.error("ledger_integrity_violation", count=len(discrepancies))
        return discrepancies

    async def _per_account_checks(self, account_id: uuid.UUID | None) -> list[Discrepancy]:
        ledger = self._uow.ledger
        return [
            *_from(DiscrepancyKind.BALANCE_MISMATCH, await ledger.balance_mismatches(account_id)),
            *_from(
                DiscrepancyKind.UNBALANCED_TRANSACTION,
                await ledger.unbalanced_transactions(account_id),
            ),
            *_from(DiscrepancyKind.BROKEN_CHAIN, await ledger.broken_chain_entries(account_id)),
            *_from(DiscrepancyKind.HELD_MISMATCH, await ledger.held_mismatches(account_id)),
        ]
