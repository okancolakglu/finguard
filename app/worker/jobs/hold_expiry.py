"""Releases FLAGGED transfers that nobody reviewed within HOLD_EXPIRY_HOURS."""

import uuid
from datetime import datetime, timedelta

import structlog
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.core import metrics
from app.core.config import Settings
from app.models.enums import AlertReviewStatus, TransactionStatus
from app.repositories.unit_of_work import UnitOfWork
from app.services.settlement import HOLD_EXPIRED, lock_transfer, release_held_transaction
from app.worker.jobs import JobResult
from app.worker.locking import exclusive

logger = structlog.get_logger(__name__)

SYSTEM_ACTOR = "system"


class HoldExpiryJob:
    name = "hold_expiry"

    def __init__(
        self,
        engine: AsyncEngine,
        session_factory: async_sessionmaker[AsyncSession],
        settings: Settings,
    ) -> None:
        self._engine = engine
        self._session_factory = session_factory
        self._settings = settings

    async def run_once(self, now: datetime) -> JobResult:
        async with exclusive(self._engine, self.name) as acquired:
            if not acquired:
                return JobResult(skipped=True)
            candidates = await self._candidates(now)
            expired = [tx_id for tx_id in candidates if await self._expire(tx_id, now)]
        if expired:
            metrics.HOLDS_EXPIRED.inc(len(expired))
            logger.info("holds_expired", count=len(expired))
        return JobResult(processed=len(expired), found=len(candidates))

    async def _candidates(self, now: datetime) -> list[uuid.UUID]:
        cutoff = now - timedelta(hours=self._settings.hold_expiry_hours)
        async with self._session_factory() as session:
            uow = UnitOfWork(session)
            return list(
                await uow.transactions.flagged_before(cutoff, self._settings.hold_expiry_batch_size)
            )

    async def _expire(self, transaction_id: uuid.UUID, now: datetime) -> bool:
        """One transfer per transaction, with the same lock order as an analyst review."""
        async with self._session_factory() as session:
            uow = UnitOfWork(session)
            locked = await lock_transfer(uow, transaction_id)
            if locked.transaction.status is not TransactionStatus.FLAGGED:
                await uow.rollback()  # reviewed meanwhile: leave it alone
                return False
            release_held_transaction(locked, reason=HOLD_EXPIRED)
            alerts = await uow.fraud_alerts.list_for_transaction(transaction_id)
            note = f"Hold expired after {self._settings.hold_expiry_hours} h without review."
            for alert in alerts:
                alert.review_status = AlertReviewStatus.EXPIRED
                alert.reviewed_at = now
                alert.review_note = note
            await uow.audit_logs.record(
                actor_id=None,  # the system; four-eyes applies to people only
                action="transfer.hold_expired",
                entity="transaction",
                entity_id=transaction_id,
                meta={"actor": SYSTEM_ACTOR, "alert_ids": [str(alert.id) for alert in alerts]},
            )
            await uow.commit()
            logger.info("hold_expired", transaction_id=str(transaction_id))
            return True
