import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, UUIDPrimaryKeyMixin, utcnow
from app.db.types import MONEY
from app.models.enums import LedgerDirection


class LedgerEntry(UUIDPrimaryKeyMixin, Base):
    """One leg of a settled money movement. Append-only (a DB trigger rejects UPDATE/DELETE).

    ``entry_seq`` numbers an account's entries 1, 2, 3, ... with no gaps. It gives the
    exact order for the ``balance_after`` chain and is the keyset for pagination.
    """

    __tablename__ = "ledger_entries"
    __table_args__ = (
        UniqueConstraint("account_id", "entry_seq"),
        CheckConstraint("amount > 0", name="amount_positive"),
        CheckConstraint("entry_seq > 0", name="entry_seq_positive"),
    )

    transaction_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("transactions.id", ondelete="RESTRICT"), index=True
    )
    account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("accounts.id", ondelete="RESTRICT"))
    entry_seq: Mapped[int] = mapped_column(BigInteger)
    direction: Mapped[LedgerDirection] = mapped_column(
        Enum(LedgerDirection, name="ledger_direction")
    )
    amount: Mapped[Decimal] = mapped_column(MONEY)
    balance_after: Mapped[Decimal] = mapped_column(MONEY)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now()
    )
