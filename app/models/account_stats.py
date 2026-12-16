import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, Numeric, func, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, utcnow


class AccountStats(Base):
    """Running statistics of a customer account's transaction amounts (Welford's algorithm).

    Created together with the account; maintained by the fraud engine.
    ``mean_amount`` and ``m2`` use unconstrained NUMERIC: they are statistics, not money,
    and need more precision than four decimals.
    """

    __tablename__ = "account_stats"
    __table_args__ = (
        CheckConstraint("tx_count >= 0", name="tx_count_non_negative"),
        CheckConstraint("m2 >= 0", name="m2_non_negative"),
    )

    account_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("accounts.id", ondelete="CASCADE"), primary_key=True
    )
    tx_count: Mapped[int] = mapped_column(BigInteger, default=0, server_default=text("0"))
    mean_amount: Mapped[Decimal] = mapped_column(
        Numeric(), default=Decimal(0), server_default=text("0")
    )
    m2: Mapped[Decimal] = mapped_column(Numeric(), default=Decimal(0), server_default=text("0"))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, server_default=func.now()
    )
