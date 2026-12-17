"""Analyst workflow: triage alerts and decide FLAGGED transfers (ADR-0018, ADR-0019)."""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Final

import structlog

from app.core import metrics
from app.core.clock import Clock
from app.core.exceptions import (
    FourEyesViolationError,
    FraudAlertNotFoundError,
    TransactionAlreadyReviewedError,
    TransactionNotReviewableError,
    TransferNotFoundError,
)
from app.models.enums import AlertReviewStatus, FraudOutcome, TransactionStatus, TransactionType
from app.models.fraud_alert import FraudAlert
from app.models.transaction import Transaction
from app.models.user import User
from app.repositories.fraud import AlertFilter, FraudCounts
from app.repositories.unit_of_work import UnitOfWork
from app.services.settlement import (
    LockedTransfer,
    lock_transfer,
    release_held_transaction,
    settle_held_transaction,
)

logger = structlog.get_logger(__name__)

DEFAULT_STATS_WINDOW: Final = timedelta(days=7)


class ReviewDecision(StrEnum):
    APPROVE = "APPROVE"
    REJECT = "REJECT"


# What each decision leaves behind: final transaction status and alert verdict.
_RESULT: Final = {
    ReviewDecision.APPROVE: (TransactionStatus.COMPLETED, AlertReviewStatus.DISMISSED),
    ReviewDecision.REJECT: (TransactionStatus.REJECTED, AlertReviewStatus.CONFIRMED),
}


@dataclass(frozen=True, slots=True)
class ReviewResult:
    transaction: Transaction
    alerts: Sequence[FraudAlert]
    already_reviewed: bool  # True: a repeat of the decision already taken, no side effects


@dataclass(frozen=True, slots=True)
class AlertDetail:
    alert: FraudAlert
    transaction: Transaction
    related_alerts: Sequence[FraudAlert]


@dataclass(frozen=True, slots=True)
class AlertPage:
    items: Sequence[FraudAlert]
    next_after: tuple[datetime, uuid.UUID] | None


class FraudReviewService:
    def __init__(self, uow: UnitOfWork, clock: Clock) -> None:
        self._uow = uow
        self._clock = clock

    async def review(
        self,
        reviewer: User,
        transaction_id: uuid.UUID,
        decision: ReviewDecision,
        note: str,
    ) -> ReviewResult:
        reviewer_id = reviewer.id
        structlog.contextvars.bind_contextvars(transaction_id=str(transaction_id))
        await self._check_four_eyes(reviewer_id, transaction_id)
        locked = await lock_transfer(self._uow, transaction_id)
        transaction = locked.transaction
        if transaction.status is not TransactionStatus.FLAGGED:
            return await self._resolved_already(transaction, decision)

        await self._apply(locked, decision)
        alerts = await self._close_alerts(transaction, decision, reviewer_id, note)
        await self._uow.audit_logs.record(
            actor_id=reviewer_id,
            action=f"transfer.review_{decision.lower()}d",
            entity="transaction",
            entity_id=transaction.id,
            meta={"decision": decision, "alert_ids": [str(alert.id) for alert in alerts]},
        )
        await self._uow.commit()
        metrics.FRAUD_REVIEWS.labels(decision=decision).inc()
        logger.info(
            "transfer_reviewed",
            reviewer_id=str(reviewer_id),
            decision=decision,
        )
        return ReviewResult(transaction, alerts, already_reviewed=False)

    async def _check_four_eyes(self, reviewer_id: uuid.UUID, transaction_id: uuid.UUID) -> None:
        """Cheap pre-check without locks; the initiator of a transfer never changes."""
        transaction = await self._uow.transactions.get(transaction_id)
        if transaction is None or transaction.type is not TransactionType.TRANSFER:
            raise TransferNotFoundError
        if transaction.initiated_by == reviewer_id:
            raise FourEyesViolationError

    async def _apply(self, locked: LockedTransfer, decision: ReviewDecision) -> None:
        if decision is ReviewDecision.APPROVE:
            await settle_held_transaction(self._uow, locked, self._clock())
        else:
            release_held_transaction(locked)

    async def _resolved_already(
        self, transaction: Transaction, decision: ReviewDecision
    ) -> ReviewResult:
        """Decided by someone else before we got the locks, or never reviewable at all."""
        transaction_id, status = transaction.id, transaction.status
        was_flagged = transaction.fraud_decision is FraudOutcome.FLAGGED
        await self._uow.rollback()  # release the locks at once: there is nothing to change
        if not was_flagged:
            raise TransactionNotReviewableError
        if status is not _RESULT[decision][0]:
            msg = f"The transaction was already reviewed; its status is {status.value}."
            raise TransactionAlreadyReviewedError(msg)
        current = await self._uow.transactions.get(transaction_id)
        if current is None:  # pragma: no cover - transactions are never deleted
            raise TransferNotFoundError
        alerts = await self._uow.fraud_alerts.list_for_transaction(transaction_id)
        return ReviewResult(current, alerts, already_reviewed=True)

    async def _close_alerts(
        self,
        transaction: Transaction,
        decision: ReviewDecision,
        reviewer_id: uuid.UUID,
        note: str,
    ) -> Sequence[FraudAlert]:
        alerts = await self._uow.fraud_alerts.list_for_transaction(transaction.id)
        reviewed_at = self._clock()
        for alert in alerts:
            alert.review_status = _RESULT[decision][1]
            alert.reviewed_by = reviewer_id
            alert.reviewed_at = reviewed_at
            alert.review_note = note
        return alerts

    # ------------------------------------------------------------ reporting

    async def list_alerts(
        self, filters: AlertFilter, after: tuple[datetime, uuid.UUID] | None, limit: int
    ) -> AlertPage:
        rows = await self._uow.fraud_alerts.list_page(filters, after, limit + 1)
        items, has_more = rows[:limit], len(rows) > limit
        last = items[-1] if has_more else None
        return AlertPage(items, (last.created_at, last.id) if last else None)

    async def get_alert(self, alert_id: uuid.UUID) -> AlertDetail:
        alert = await self._uow.fraud_alerts.get(alert_id)
        if alert is None:
            raise FraudAlertNotFoundError
        transaction = await self._uow.transactions.get(alert.transaction_id)
        if transaction is None:  # pragma: no cover - foreign key
            raise FraudAlertNotFoundError
        related = await self._uow.fraud_alerts.list_for_transaction(transaction.id)
        return AlertDetail(alert, transaction, related)

    async def stats(
        self, created_from: datetime | None, created_to: datetime | None
    ) -> tuple[datetime, datetime, FraudCounts]:
        end = created_to or self._clock()
        start = created_from or end - DEFAULT_STATS_WINDOW
        return start, end, await self._uow.fraud_alerts.counts(start, end)
