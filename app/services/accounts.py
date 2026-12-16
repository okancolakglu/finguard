import uuid
from collections.abc import Sequence
from dataclasses import dataclass

import structlog

from app.core.exceptions import AccountNotFoundError
from app.models.account import Account
from app.models.account_stats import AccountStats
from app.models.enums import AccountStatus, Currency, Role
from app.models.ledger_entry import LedgerEntry
from app.models.user import User
from app.repositories.unit_of_work import UnitOfWork

# Staff may inspect any account (fraud review, support); users only their own.
_STAFF_ROLES = frozenset({Role.ANALYST, Role.ADMIN})

logger = structlog.get_logger(__name__)


@dataclass(frozen=True, slots=True)
class LedgerPage:
    entries: Sequence[LedgerEntry]
    next_before_seq: int | None  # pass back to continue; None on the last page


class AccountService:
    def __init__(self, uow: UnitOfWork) -> None:
        self._uow = uow

    async def open_account(self, owner: User, currency: Currency) -> Account:
        # Stats row is inserted in the same flush/transaction (fraud baseline).
        account = await self._uow.accounts.add(
            Account(owner_id=owner.id, currency=currency, stats=AccountStats())
        )
        await self._uow.commit()
        logger.info("account_opened", account_id=str(account.id), owner_id=str(owner.id))
        return account

    async def list_accounts(self, owner: User) -> Sequence[Account]:
        return await self._uow.accounts.list_by_owner(owner.id)

    async def get_account(self, actor: User, account_id: uuid.UUID) -> Account:
        account = await self._uow.accounts.get(account_id)
        # 404 (not 403) for someone else's account: do not reveal that it exists.
        if account is None or not self._can_view(actor, account):
            raise AccountNotFoundError
        return account

    async def get_ledger(
        self, actor: User, account_id: uuid.UUID, before_seq: int | None, limit: int
    ) -> LedgerPage:
        """Newest first. Keyset on entry_seq: stable when new entries arrive meanwhile."""
        await self.get_account(actor, account_id)  # same visibility rules (404 otherwise)
        rows = await self._uow.ledger.list_page(account_id, before_seq, limit + 1)
        entries, has_more = rows[:limit], len(rows) > limit
        return LedgerPage(entries, entries[-1].entry_seq if has_more else None)

    async def set_status(
        self, actor: User, account_id: uuid.UUID, status: AccountStatus
    ) -> Account:
        account = await self._uow.accounts.get_for_update(account_id)
        if account is None or account.is_system:
            raise AccountNotFoundError
        previous, account.status = account.status, status
        await self._uow.audit_logs.record(
            actor_id=actor.id,
            action="account.status_changed",
            entity="account",
            entity_id=account.id,
            meta={"from": previous.value, "to": status.value},
        )
        await self._uow.commit()
        logger.info(
            "account_status_changed",
            actor_id=str(actor.id),
            account_id=str(account.id),
            status=status,
        )
        return account

    @staticmethod
    def _can_view(actor: User, account: Account) -> bool:
        if account.is_system:  # treasury accounts never surface through user endpoints
            return False
        return account.owner_id == actor.id or actor.role in _STAFF_ROLES
