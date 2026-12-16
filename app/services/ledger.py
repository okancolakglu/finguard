"""Double-entry posting: the only code path that changes account balances (ADR-0010)."""

from decimal import Decimal

from app.core.exceptions import CurrencyMismatchError
from app.db.base import utcnow
from app.models.account import Account
from app.models.enums import LedgerDirection
from app.models.ledger_entry import LedgerEntry
from app.models.transaction import Transaction
from app.repositories.unit_of_work import UnitOfWork


def signed_amount(direction: LedgerDirection, amount: Decimal) -> Decimal:
    """Effect of an entry on the account balance: CREDIT adds, DEBIT subtracts."""
    return amount if direction is LedgerDirection.CREDIT else -amount


def ensure_same_currency(currency: str, *accounts: Account) -> None:
    if any(account.currency != currency for account in accounts):
        raise CurrencyMismatchError


async def post_double_entry(
    uow: UnitOfWork, transaction: Transaction, *, debit: Account, credit: Account
) -> tuple[LedgerEntry, LedgerEntry]:
    """Write one DEBIT and one CREDIT for ``transaction.amount`` and update both balances.

    Precondition: both account rows are locked (``get_for_update_ordered``), so the
    entry_seq and balance_after values computed here cannot race. The caller commits.
    """
    ensure_same_currency(transaction.currency, debit, credit)
    debit_entry = await _append(uow, transaction, debit, LedgerDirection.DEBIT)
    credit_entry = await _append(uow, transaction, credit, LedgerDirection.CREDIT)
    await uow.ledger.add_all([debit_entry, credit_entry])
    return debit_entry, credit_entry


async def _append(
    uow: UnitOfWork, transaction: Transaction, account: Account, direction: LedgerDirection
) -> LedgerEntry:
    account.balance += signed_amount(direction, transaction.amount)
    return LedgerEntry(
        transaction_id=transaction.id,
        account_id=account.id,
        entry_seq=await uow.ledger.last_entry_seq(account.id) + 1,
        direction=direction,
        amount=transaction.amount,
        balance_after=account.balance,
        created_at=utcnow(),
    )
