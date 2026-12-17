import time
import uuid
from collections.abc import Collection, Sequence
from decimal import Decimal

from sqlalchemy import Select, func, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import metrics
from app.core.exceptions import AccountAlreadyExistsError
from app.db.errors import violated_constraint
from app.db.types import ZERO
from app.models.account import Account

_OWNER_CURRENCY_UNIQUE = "uq_accounts_owner_id_currency"


class AccountRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(self, account: Account) -> Account:
        self._session.add(account)
        try:
            await self._session.flush()
        except IntegrityError as exc:
            if violated_constraint(exc) == _OWNER_CURRENCY_UNIQUE:
                raise AccountAlreadyExistsError from exc
            raise
        return account

    async def get(self, account_id: uuid.UUID) -> Account | None:
        return await self._session.get(Account, account_id)

    async def get_for_update(self, account_id: uuid.UUID) -> Account | None:
        locked = await self.get_for_update_ordered([account_id])
        return locked[0] if locked else None

    @staticmethod
    def lock_query(account_ids: Collection[uuid.UUID]) -> Select[Account]:
        return (
            select(Account)
            .where(Account.id.in_(account_ids))
            .order_by(Account.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )

    async def get_for_update_ordered(self, account_ids: Collection[uuid.UUID]) -> list[Account]:
        """Lock several accounts in one statement, always in ascending id order.

        Postgres locks rows as the (sorted) result is produced, so every caller acquires
        locks in the same global order and two transactions can never wait on each other
        in a cycle (no deadlock). populate_existing refreshes already-loaded instances.
        """
        started = time.perf_counter()
        result = await self._session.scalars(self.lock_query(account_ids))
        accounts = list(result.all())
        metrics.ACCOUNT_LOCK_WAIT.observe(time.perf_counter() - started)
        return accounts

    async def get_or_create_system_account(self, currency: str) -> Account:
        """Race-safe lazy creation of the treasury account for ``currency``.

        Concurrent callers block on the partial unique index until the first inserter
        commits; the losers' INSERT then does nothing and the re-select (a fresh snapshot
        under READ COMMITTED) finds the winner's row. No lock is taken on an existing row.
        """
        await self._session.execute(
            insert(Account)
            .values(id=uuid.uuid4(), currency=currency, is_system=True, owner_id=None)
            .on_conflict_do_nothing(index_elements=["currency"], index_where=text("is_system"))
        )
        account = await self._session.scalar(
            select(Account).where(Account.is_system, Account.currency == currency)
        )
        if account is None:  # pragma: no cover - impossible after the upsert above
            msg = f"treasury account for {currency} missing after upsert"
            raise RuntimeError(msg)
        return account

    async def list_by_owner(self, owner_id: uuid.UUID) -> Sequence[Account]:
        result = await self._session.scalars(
            select(Account).where(Account.owner_id == owner_id).order_by(Account.created_at)
        )
        return result.all()

    async def total_balance(self) -> Decimal:
        """Sum of every balance, treasury included. Double-entry makes this exactly zero."""
        total = await self._session.scalar(select(func.coalesce(func.sum(Account.balance), 0)))
        return Decimal(total) if total is not None else ZERO
