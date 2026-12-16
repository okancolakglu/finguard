import uuid
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import CHAR, CheckConstraint, Enum, ForeignKey, Index, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.db.types import MONEY, ZERO
from app.models.enums import AccountStatus

if TYPE_CHECKING:
    from app.models.account_stats import AccountStats


class Account(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A single-currency wallet. ``balance`` caches the ledger; ``held_amount`` is reserved.

    System (treasury) accounts have no owner and may go negative: they are the
    counterparty of money entering the platform (ADR-0011).
    """

    __tablename__ = "accounts"
    __table_args__ = (
        UniqueConstraint("owner_id", "currency"),
        CheckConstraint("is_system OR balance >= 0", name="balance_non_negative"),
        CheckConstraint("held_amount >= 0", name="held_amount_non_negative"),
        CheckConstraint("is_system OR held_amount <= balance", name="held_amount_within_balance"),
        CheckConstraint("currency ~ '^[A-Z]{3}$'", name="currency_iso_4217"),
        CheckConstraint("is_system = (owner_id IS NULL)", name="system_accounts_have_no_owner"),
        Index(
            "uq_accounts_system_currency",
            "currency",
            unique=True,
            postgresql_where=text("is_system"),
        ),
    )

    # No separate index: the (owner_id, currency) unique index already serves owner lookups.
    owner_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    currency: Mapped[str] = mapped_column(CHAR(3))
    is_system: Mapped[bool] = mapped_column(default=False, server_default=text("false"))
    balance: Mapped[Decimal] = mapped_column(MONEY, default=ZERO, server_default=text("0"))
    held_amount: Mapped[Decimal] = mapped_column(MONEY, default=ZERO, server_default=text("0"))
    status: Mapped[AccountStatus] = mapped_column(
        Enum(AccountStatus, name="account_status"),
        default=AccountStatus.ACTIVE,
        server_default=AccountStatus.ACTIVE.value,
    )

    # Inserted in the same flush as a new customer account; never lazy-loaded (async).
    stats: Mapped["AccountStats | None"] = relationship(lazy="raise", cascade="all")

    @property
    def available_balance(self) -> Decimal:
        return self.balance - self.held_amount
