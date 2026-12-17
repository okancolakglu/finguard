"""Resolve a FLAGGED transfer whose funds are held (the analyst review flow, ADR-0018).

Global lock order (ADR-0014): account rows in ascending id order, *then* the transaction
row. Transfers lock the same accounts the same way and never lock a transaction row, so
no wait-for cycle is possible. The status is re-read under the locks: whatever another
analyst did before we got them is what we decide on.
"""

import uuid
from dataclasses import dataclass
from datetime import datetime

from app.core.exceptions import (
    SettlementBlockedError,
    TransactionNotReviewableError,
    TransferNotFoundError,
)
from app.models.account import Account
from app.models.enums import AccountStatus, TransactionStatus, TransactionType
from app.models.transaction import Transaction
from app.repositories.unit_of_work import UnitOfWork
from app.services.fraud.stats import record_completed_amount
from app.services.ledger import post_double_entry

REVIEW_REJECTED = "REVIEW_REJECTED"
HOLD_EXPIRED = "HOLD_EXPIRED"


@dataclass(frozen=True, slots=True)
class LockedTransfer:
    transaction: Transaction
    source: Account
    destination: Account


async def lock_transfer(uow: UnitOfWork, transaction_id: uuid.UUID) -> LockedTransfer:
    """Lock both accounts (ordered), then the transaction row, and re-read its state."""
    unlocked = await uow.transactions.get(transaction_id)
    if (
        unlocked is None
        or unlocked.type is not TransactionType.TRANSFER
        or unlocked.source_account_id is None
    ):
        raise TransferNotFoundError
    source_id, destination_id = unlocked.source_account_id, unlocked.destination_account_id
    locked = {
        account.id: account
        for account in await uow.accounts.get_for_update_ordered([source_id, destination_id])
    }
    transaction = await uow.transactions.get_for_update(transaction_id)
    if transaction is None:  # pragma: no cover - transactions are never deleted
        raise TransferNotFoundError
    return LockedTransfer(transaction, locked[source_id], locked[destination_id])


def ensure_flagged(transaction: Transaction) -> None:
    if transaction.status is not TransactionStatus.FLAGGED:
        raise TransactionNotReviewableError


async def settle_held_transaction(uow: UnitOfWork, locked: LockedTransfer, now: datetime) -> None:
    """Approve: release the hold, move the money, fold the amount into the stats."""
    transaction, source, destination = locked.transaction, locked.source, locked.destination
    ensure_flagged(transaction)
    if any(account.status is not AccountStatus.ACTIVE for account in (source, destination)):
        raise SettlementBlockedError
    source.held_amount -= transaction.amount
    await post_double_entry(uow, transaction, debit=source, credit=destination)
    transaction.status = TransactionStatus.COMPLETED
    transaction.completed_at = now
    stats = await uow.account_stats.get(source.id)
    if stats is not None:
        record_completed_amount(stats, transaction.amount)


def release_held_transaction(locked: LockedTransfer, reason: str = REVIEW_REJECTED) -> None:
    """Reject: release the hold; nothing moves. Allowed whatever the account status.

    The change is flushed with the caller's commit.
    """
    transaction = locked.transaction
    ensure_flagged(transaction)
    locked.source.held_amount -= transaction.amount
    transaction.status = TransactionStatus.REJECTED
    transaction.failure_reason = reason
