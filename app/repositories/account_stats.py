import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.account_stats import AccountStats


class AccountStatsRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get(self, account_id: uuid.UUID) -> AccountStats | None:
        """Read under the account's row lock: stats only change while it is held."""
        return await self._session.get(AccountStats, account_id)
