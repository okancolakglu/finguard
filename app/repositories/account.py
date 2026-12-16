import uuid
from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AccountAlreadyExistsError
from app.db.errors import violated_constraint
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
        # populate_existing: always emit the locking SELECT and refresh any cached instance.
        return await self._session.scalar(
            select(Account)
            .where(Account.id == account_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )

    async def list_by_owner(self, owner_id: uuid.UUID) -> Sequence[Account]:
        result = await self._session.scalars(
            select(Account).where(Account.owner_id == owner_id).order_by(Account.created_at)
        )
        return result.all()
