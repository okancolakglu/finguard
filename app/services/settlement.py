"""Resolve a FLAGGED transfer whose funds are held (used by the analyst review flow).

Precondition for both helpers: the caller holds the transaction row lock
(``TransactionRepository.get_for_update``) and commits afterwards. Locking the
transaction first serialises two analysts deciding the same case; the account locks
taken here are ordered by id like every other money movement (no deadlock).
"""

from app.core.exceptions import AccountNotActiveError, TransactionNotFlaggedError
from app.db.base import utcnow
from app.models.account import Account
from app.models.enums import AccountStatus, TransactionStatus, TransactionType
from app.models.transaction import Transaction
from app.repositories.unit_of_work import UnitOfWork
from app.services.ledger import post_double_entry

REVIEW_REJECTED = "REVIEW_REJECTED"


async def settle_held_transaction(uow: UnitOfWork, transaction: Transaction) -> None:
    """Approve: release the hold, move the money (DEBIT source, CREDIT destination)."""
    source, destination = await _lock_parties(uow, transaction)
    if any(account.status is not AccountStatus.ACTIVE for account in (source, destination)):
        raise AccountNotActiveError
    source.held_amount -= transaction.amount
    await post_double_entry(uow, transaction, debit=source, credit=destination)
    transaction.status = TransactionStatus.COMPLETED
    transaction.completed_at = utcnow()


async def release_held_transaction(
    uow: UnitOfWork, transaction: Transaction, reason: str = REVIEW_REJECTED
) -> None:
    """Reject: release the hold; nothing moves. Allowed whatever the account status."""
    source, _ = await _lock_parties(uow, transaction)
    source.held_amount -= transaction.amount
    transaction.status = TransactionStatus.REJECTED
    transaction.failure_reason = reason


async def _lock_parties(uow: UnitOfWork, transaction: Transaction) -> tuple[Account, Account]:
    if (
        transaction.type is not TransactionType.TRANSFER
        or transaction.status is not TransactionStatus.FLAGGED
        or transaction.source_account_id is None
    ):
        raise TransactionNotFlaggedError
    source_id, destination_id = transaction.source_account_id, transaction.destination_account_id
    locked = {
        account.id: account
        for account in await uow.accounts.get_for_update_ordered([source_id, destination_id])
    }
    return locked[source_id], locked[destination_id]
