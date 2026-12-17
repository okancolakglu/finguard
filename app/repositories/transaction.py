import uuid
from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import select, tuple_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import DuplicateIdempotencyKeyError
from app.db.errors import violated_constraint
from app.models.enums import TransactionStatus, TransactionType
from app.models.transaction import Transaction

_IDEMPOTENCY_UNIQUE = "uq_transactions_initiated_by_idempotency_key"


class TransactionRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(self, transaction: Transaction) -> Transaction:
        """Insert now (flush), so a duplicate idempotency key fails before any money moves.

        If another request with the same key is still uncommitted, Postgres makes this
        INSERT wait for it, then raises the unique violation once it commits.
        """
        self._session.add(transaction)
        try:
            await self._session.flush()
        except IntegrityError as exc:
            if violated_constraint(exc) == _IDEMPOTENCY_UNIQUE:
                raise DuplicateIdempotencyKeyError from exc
            raise
        return transaction

    async def get(self, transaction_id: uuid.UUID) -> Transaction | None:
        return await self._session.get(Transaction, transaction_id)

    async def get_for_update(self, transaction_id: uuid.UUID) -> Transaction | None:
        return await self._session.scalar(
            select(Transaction)
            .where(Transaction.id == transaction_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )

    async def get_by_idempotency_key(
        self, initiated_by: uuid.UUID, idempotency_key: str
    ) -> Transaction | None:
        return await self._session.scalar(
            select(Transaction).where(
                Transaction.initiated_by == initiated_by,
                Transaction.idempotency_key == idempotency_key,
            )
        )

    async def list_transfers_page(
        self,
        initiated_by: uuid.UUID,
        *,
        status: TransactionStatus | None,
        after: tuple[datetime, uuid.UUID] | None,
        limit: int,
    ) -> Sequence[Transaction]:
        """Newest first; keyset on (created_at, id) served by ix_transactions_initiated_by_*."""
        query = select(Transaction).where(
            Transaction.initiated_by == initiated_by,
            Transaction.type == TransactionType.TRANSFER,
        )
        if status is not None:
            query = query.where(Transaction.status == status)
        if after is not None:
            query = query.where(tuple_(Transaction.created_at, Transaction.id) < tuple_(*after))
        result = await self._session.scalars(
            query.order_by(Transaction.created_at.desc(), Transaction.id.desc()).limit(limit)
        )
        return result.all()

    async def flagged_before(self, cutoff: datetime, limit: int) -> Sequence[uuid.UUID]:
        """Held transfers created before ``cutoff``, oldest first (partial index)."""
        result = await self._session.scalars(
            select(Transaction.id)
            .where(Transaction.status == TransactionStatus.FLAGGED)
            .where(Transaction.created_at < cutoff)
            .order_by(Transaction.created_at)
            .limit(limit)
        )
        return result.all()
