import uuid
from decimal import Decimal

from sqlalchemy import CHAR, CheckConstraint, Enum, ForeignKey, Numeric, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.models.enums import AccountStatus

MONEY = Numeric(19, 4)
ZERO = Decimal("0.0000")


class Account(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A single-currency wallet. ``balance`` caches the ledger; ``held_amount`` is reserved."""

    __tablename__ = "accounts"
    __table_args__ = (
        UniqueConstraint("owner_id", "currency"),
        CheckConstraint("balance >= 0", name="balance_non_negative"),
        CheckConstraint("held_amount >= 0", name="held_amount_non_negative"),
        CheckConstraint("held_amount <= balance", name="held_amount_within_balance"),
        CheckConstraint("currency ~ '^[A-Z]{3}$'", name="currency_iso_4217"),
    )

    # No separate index: the (owner_id, currency) unique index already serves owner lookups.
    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    currency: Mapped[str] = mapped_column(CHAR(3))
    balance: Mapped[Decimal] = mapped_column(MONEY, default=ZERO, server_default=text("0"))
    held_amount: Mapped[Decimal] = mapped_column(MONEY, default=ZERO, server_default=text("0"))
    status: Mapped[AccountStatus] = mapped_column(
        Enum(AccountStatus, name="account_status"),
        default=AccountStatus.ACTIVE,
        server_default=AccountStatus.ACTIVE.value,
    )

    @property
    def available_balance(self) -> Decimal:
        return self.balance - self.held_amount
