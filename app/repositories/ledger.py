"""Ledger persistence and the SQL behind the integrity checks."""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from sqlalchemy import ColumnElement, Select, case, func, literal, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.types import MONEY
from app.models.account import Account
from app.models.enums import LedgerDirection, TransactionStatus
from app.models.ledger_entry import LedgerEntry
from app.models.transaction import Transaction


def _signed_amount() -> ColumnElement[Decimal]:
    return case(
        (LedgerEntry.direction == LedgerDirection.CREDIT, LedgerEntry.amount),
        else_=-LedgerEntry.amount,
    )


@dataclass(frozen=True, slots=True)
class Mismatch:
    """A stored value that disagrees with the value recomputed from the ledger."""

    subject_id: uuid.UUID
    expected: Decimal
    actual: Decimal


class LedgerRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add_all(self, entries: Sequence[LedgerEntry]) -> None:
        self._session.add_all(entries)
        await self._session.flush()

    async def last_entry_seq(self, account_id: uuid.UUID) -> int:
        """Highest entry_seq of the account (0 if none). Call with the account row locked."""
        seq = await self._session.scalar(
            select(func.max(LedgerEntry.entry_seq)).where(LedgerEntry.account_id == account_id)
        )
        return seq or 0

    @staticmethod
    def page_query(
        account_id: uuid.UUID, before_seq: int | None, limit: int
    ) -> Select[LedgerEntry]:
        """Newest first. Keyset: ``entry_seq < before_seq`` uses the unique index directly."""
        query = select(LedgerEntry).where(LedgerEntry.account_id == account_id)
        if before_seq is not None:
            query = query.where(LedgerEntry.entry_seq < before_seq)
        return query.order_by(LedgerEntry.entry_seq.desc()).limit(limit)

    async def list_page(
        self, account_id: uuid.UUID, before_seq: int | None, limit: int
    ) -> Sequence[LedgerEntry]:
        result = await self._session.scalars(self.page_query(account_id, before_seq, limit))
        return result.all()

    # ------------------------------------------------------------ integrity queries

    async def balance_mismatches(self, account_id: uuid.UUID | None = None) -> list[Mismatch]:
        """Accounts whose cached balance differs from SUM(credits) - SUM(debits)."""
        net = (
            select(LedgerEntry.account_id, func.sum(_signed_amount()).label("net"))
            .group_by(LedgerEntry.account_id)
            .subquery()
        )
        ledger_balance = func.coalesce(net.c.net, 0)
        query = (
            select(Account.id, ledger_balance, Account.balance)
            .outerjoin(net, net.c.account_id == Account.id)
            .where(Account.balance != ledger_balance)
        )
        if account_id is not None:
            query = query.where(Account.id == account_id)
        return await self._mismatches(query)

    async def unbalanced_transactions(self, account_id: uuid.UUID | None = None) -> list[Mismatch]:
        """Transactions whose entries do not sum to zero (expected 0, actual = the sum)."""
        total = func.sum(_signed_amount())
        query = (
            select(LedgerEntry.transaction_id, literal(Decimal(0), MONEY), total)
            .group_by(LedgerEntry.transaction_id)
            .having(total != 0)
        )
        if account_id is not None:
            touching = select(LedgerEntry.transaction_id).where(
                LedgerEntry.account_id == account_id
            )
            query = query.where(LedgerEntry.transaction_id.in_(touching))
        return await self._mismatches(query)

    async def broken_chain_entries(self, account_id: uuid.UUID | None = None) -> list[Mismatch]:
        """Entries whose balance_after is not the running sum, or whose seq has a gap."""
        by_account = LedgerEntry.account_id
        in_order = LedgerEntry.entry_seq
        chain = select(
            LedgerEntry.id,
            LedgerEntry.account_id,
            LedgerEntry.entry_seq,
            LedgerEntry.balance_after,
            func.sum(_signed_amount())
            .over(partition_by=by_account, order_by=in_order)
            .label("running"),
            func.row_number().over(partition_by=by_account, order_by=in_order).label("position"),
        )
        if account_id is not None:
            chain = chain.where(LedgerEntry.account_id == account_id)
        sub = chain.subquery()
        query = select(sub.c.id, sub.c.running, sub.c.balance_after).where(
            or_(sub.c.balance_after != sub.c.running, sub.c.entry_seq != sub.c.position)
        )
        return await self._mismatches(query)

    async def held_mismatches(self, account_id: uuid.UUID | None = None) -> list[Mismatch]:
        """Accounts whose held_amount differs from the sum of their FLAGGED (held) transfers."""
        held = (
            select(Transaction.source_account_id, func.sum(Transaction.amount).label("held"))
            .where(Transaction.status == TransactionStatus.FLAGGED)
            .group_by(Transaction.source_account_id)
            .subquery()
        )
        expected = func.coalesce(held.c.held, 0)
        query = (
            select(Account.id, expected, Account.held_amount)
            .outerjoin(held, held.c.source_account_id == Account.id)
            .where(Account.held_amount != expected)
        )
        if account_id is not None:
            query = query.where(Account.id == account_id)
        return await self._mismatches(query)

    async def _mismatches(self, query: Select[uuid.UUID, Any, Any]) -> list[Mismatch]:
        rows = await self._session.execute(query)
        return [
            Mismatch(subject_id=row[0], expected=Decimal(row[1]), actual=Decimal(row[2]))
            for row in rows.all()
        ]
