"""Admin top-up: money enters the platform from the currency's treasury account."""

import uuid
from dataclasses import dataclass
from decimal import Decimal

import structlog

from app.core.config import Settings
from app.core.exceptions import (
    AccountNotActiveError,
    AccountNotFoundError,
    AmountLimitExceededError,
)
from app.core.money import format_money
from app.db.base import utcnow
from app.models.account import Account
from app.models.enums import AccountStatus, TransactionStatus, TransactionType
from app.models.transaction import Transaction
from app.models.user import User
from app.repositories.unit_of_work import UnitOfWork
from app.services.ledger import post_double_entry

logger = structlog.get_logger(__name__)


@dataclass(frozen=True, slots=True)
class DepositResult:
    transaction: Transaction
    account: Account


class DepositService:
    def __init__(self, uow: UnitOfWork, settings: Settings) -> None:
        self._uow = uow
        self._settings = settings

    async def deposit(
        self, actor: User, account_id: uuid.UUID, amount: Decimal, reference: str | None
    ) -> DepositResult:
        """One DB transaction: DEBIT treasury, CREDIT the account, record the transaction.

        Not idempotent: a retried request deposits twice.
        """
        if amount > self._settings.max_deposit_amount:
            raise AmountLimitExceededError
        target = await self._uow.accounts.get(account_id)
        if target is None or target.is_system:
            raise AccountNotFoundError

        treasury_ref = await self._uow.accounts.get_or_create_system_account(target.currency)
        treasury, target = await self._lock_pair(treasury_ref.id, target.id)
        if target.status is not AccountStatus.ACTIVE:
            raise AccountNotActiveError

        transaction = await self._uow.transactions.add(
            Transaction(
                type=TransactionType.DEPOSIT,
                status=TransactionStatus.COMPLETED,
                amount=amount,
                currency=target.currency,
                source_account_id=treasury.id,
                destination_account_id=target.id,
                initiated_by=actor.id,
                reference=reference,
                completed_at=utcnow(),
            )
        )
        await post_double_entry(self._uow, transaction, debit=treasury, credit=target)
        await self._uow.audit_logs.record(
            actor_id=actor.id,
            action="account.deposit",
            entity="account",
            entity_id=target.id,
            meta={
                "transaction_id": str(transaction.id),
                "amount": format_money(amount),
                "currency": target.currency,
            },
        )
        await self._uow.commit()
        logger.info(
            "deposit_completed",
            transaction_id=str(transaction.id),
            account_id=str(target.id),
            actor_id=str(actor.id),
        )
        return DepositResult(transaction=transaction, account=target)

    async def _lock_pair(
        self, treasury_id: uuid.UUID, account_id: uuid.UUID
    ) -> tuple[Account, Account]:
        locked = {
            account.id: account
            for account in await self._uow.accounts.get_for_update_ordered(
                [treasury_id, account_id]
            )
        }
        return locked[treasury_id], locked[account_id]
