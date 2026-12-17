"""Periodic ledger verification. Reports discrepancies; never changes any data."""

from datetime import datetime

import structlog
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.core import metrics
from app.repositories.unit_of_work import UnitOfWork
from app.services.ledger_integrity import LedgerIntegrityService
from app.worker.jobs import JobResult
from app.worker.locking import exclusive

logger = structlog.get_logger(__name__)


class ReconciliationJob:
    name = "reconciliation"

    def __init__(
        self, engine: AsyncEngine, session_factory: async_sessionmaker[AsyncSession]
    ) -> None:
        self._engine = engine
        self._session_factory = session_factory

    async def run_once(self, now: datetime) -> JobResult:
        del now  # the check is about the current state, not a time window
        async with exclusive(self._engine, self.name) as acquired:
            if not acquired:
                return JobResult(skipped=True)
            async with self._session_factory() as session:
                discrepancies = await LedgerIntegrityService(UnitOfWork(session)).verify_all()
        metrics.LEDGER_DISCREPANCIES.set(len(discrepancies))
        for discrepancy in discrepancies:
            logger.error(
                "ledger_discrepancy",
                kind=discrepancy.kind,
                subject_id=str(discrepancy.subject_id) if discrepancy.subject_id else None,
                expected=str(discrepancy.expected),
                actual=str(discrepancy.actual),
            )
        return JobResult(found=len(discrepancies))
