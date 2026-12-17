"""Fraud persistence: the rules' read port, alerts, and analyst reporting queries."""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import Select, exists, func, select, tuple_
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import AlertReviewStatus, TransactionStatus, TransactionType
from app.models.fraud_alert import FraudAlert
from app.models.transaction import Transaction


class FraudReadRepository:
    """Implements ``FraudReadPort``. Each query runs in its own SAVEPOINT: if it fails, the
    rule fails open (ADR-0016) and the surrounding money transaction stays usable.
    """

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def count_transfers_since(self, source_account_id: uuid.UUID, since: datetime) -> int:
        return int(await self._isolated(self.recent_transfers_query(source_account_id, since)) or 0)

    async def has_completed_transfer(
        self, initiated_by: uuid.UUID, destination_account_id: uuid.UUID
    ) -> bool:
        query = self.completed_transfer_exists_query(initiated_by, destination_account_id)
        return bool(await self._isolated(query))

    @staticmethod
    def recent_transfers_query(source_account_id: uuid.UUID, since: datetime) -> Select[int]:
        return (
            select(func.count())
            .select_from(Transaction)
            .where(
                Transaction.source_account_id == source_account_id,
                Transaction.type == TransactionType.TRANSFER,
                Transaction.created_at >= since,
            )
        )

    @staticmethod
    def completed_transfer_exists_query(
        initiated_by: uuid.UUID, destination_account_id: uuid.UUID
    ) -> Select[bool]:
        return select(
            exists().where(
                Transaction.initiated_by == initiated_by,
                Transaction.destination_account_id == destination_account_id,
                Transaction.type == TransactionType.TRANSFER,
                Transaction.status == TransactionStatus.COMPLETED,
            )
        )

    async def _isolated[T](self, query: Select[T]) -> T | None:
        async with self._session.begin_nested():
            return await self._session.scalar(query)


@dataclass(frozen=True, slots=True)
class AlertFilter:
    review_status: AlertReviewStatus | None = None
    rule_code: str | None = None
    created_from: datetime | None = None
    created_to: datetime | None = None


@dataclass(frozen=True, slots=True)
class FraudCounts:
    by_decision: dict[str, int]
    by_rule: dict[str, int]
    by_review_status: dict[str, int]


class FraudAlertRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add_all(self, alerts: Sequence[FraudAlert]) -> None:
        self._session.add_all(alerts)
        await self._session.flush()

    async def get(self, alert_id: uuid.UUID) -> FraudAlert | None:
        return await self._session.get(FraudAlert, alert_id)

    async def list_for_transaction(self, transaction_id: uuid.UUID) -> Sequence[FraudAlert]:
        result = await self._session.scalars(
            select(FraudAlert)
            .where(FraudAlert.transaction_id == transaction_id)
            .order_by(FraudAlert.rule_code)
        )
        return result.all()

    async def list_page(
        self, filters: AlertFilter, after: tuple[datetime, uuid.UUID] | None, limit: int
    ) -> Sequence[FraudAlert]:
        result = await self._session.scalars(self.page_query(filters, after, limit))
        return result.all()

    @staticmethod
    def page_query(
        filters: AlertFilter, after: tuple[datetime, uuid.UUID] | None, limit: int
    ) -> Select[FraudAlert]:
        """Newest first; keyset on (created_at, id)."""
        query = select(FraudAlert)
        if filters.review_status is not None:
            query = query.where(FraudAlert.review_status == filters.review_status)
        if filters.rule_code is not None:
            query = query.where(FraudAlert.rule_code == filters.rule_code)
        if filters.created_from is not None:
            query = query.where(FraudAlert.created_at >= filters.created_from)
        if filters.created_to is not None:
            query = query.where(FraudAlert.created_at < filters.created_to)
        if after is not None:
            query = query.where(tuple_(FraudAlert.created_at, FraudAlert.id) < tuple_(*after))
        return query.order_by(FraudAlert.created_at.desc(), FraudAlert.id.desc()).limit(limit)

    async def counts(self, created_from: datetime, created_to: datetime) -> FraudCounts:
        decisions = await self._session.execute(
            select(Transaction.fraud_decision, func.count())
            .where(
                Transaction.type == TransactionType.TRANSFER,
                Transaction.fraud_decision.is_not(None),
                Transaction.created_at >= created_from,
                Transaction.created_at < created_to,
            )
            .group_by(Transaction.fraud_decision)
        )
        in_range = (FraudAlert.created_at >= created_from, FraudAlert.created_at < created_to)
        rules = await self._session.execute(
            select(FraudAlert.rule_code, func.count())
            .where(*in_range)
            .group_by(FraudAlert.rule_code)
        )
        reviews = await self._session.execute(
            select(FraudAlert.review_status, func.count())
            .where(*in_range)
            .group_by(FraudAlert.review_status)
        )
        return FraudCounts(
            by_decision={str(row[0]): int(row[1]) for row in decisions.all()},
            by_rule={str(row[0]): int(row[1]) for row in rules.all()},
            by_review_status={str(row[0]): int(row[1]) for row in reviews.all()},
        )
