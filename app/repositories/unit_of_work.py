"""Unit of work: one session (= one transaction) shared by the repositories of a use case."""

from sqlalchemy.ext.asyncio import AsyncSession

from app.repositories.account import AccountRepository
from app.repositories.account_stats import AccountStatsRepository
from app.repositories.audit_log import AuditLogRepository
from app.repositories.fraud import FraudAlertRepository, FraudReadRepository
from app.repositories.ledger import LedgerRepository
from app.repositories.refresh_token import RefreshTokenRepository
from app.repositories.transaction import TransactionRepository
from app.repositories.user import UserRepository


class UnitOfWork:
    """Services call ``commit()`` exactly once, when the use case succeeded.

    Anything not committed is rolled back when the owning session closes, so an
    exception anywhere in a request leaves the database untouched.
    """

    def __init__(self, session: AsyncSession) -> None:
        self._session = session
        self.users = UserRepository(session)
        self.refresh_tokens = RefreshTokenRepository(session)
        self.accounts = AccountRepository(session)
        self.transactions = TransactionRepository(session)
        self.ledger = LedgerRepository(session)
        self.audit_logs = AuditLogRepository(session)
        self.account_stats = AccountStatsRepository(session)
        self.fraud_alerts = FraudAlertRepository(session)
        self.fraud_reads = FraudReadRepository(session)

    async def commit(self) -> None:
        await self._session.commit()

    async def rollback(self) -> None:
        """Discard the current transaction so the session can start a fresh one.

        Expires every loaded instance: read what you still need (ids) beforehand.
        """
        await self._session.rollback()
