import uuid
from datetime import datetime
from decimal import Decimal
from ipaddress import IPv4Address, IPv6Address
from typing import Any

from sqlalchemy import (
    CHAR,
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    SmallInteger,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import INET, JSON, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, UUIDPrimaryKeyMixin, utcnow
from app.db.types import MONEY
from app.models.enums import FraudOutcome, TransactionStatus, TransactionType


class Transaction(UUIDPrimaryKeyMixin, Base):
    """A business-level money movement. Its settled effect lives in ``ledger_entries``.

    Transfers are idempotent per (initiated_by, idempotency_key); the first response is
    stored on the row so a retry replays it verbatim (ADR-0013). Deposits carry no key.
    """

    __tablename__ = "transactions"
    __table_args__ = (
        CheckConstraint("amount > 0", name="amount_positive"),
        CheckConstraint("currency ~ '^[A-Z]{3}$'", name="currency_iso_4217"),
        CheckConstraint(
            "source_account_id IS DISTINCT FROM destination_account_id", name="distinct_accounts"
        ),
        CheckConstraint("fraud_score BETWEEN 0 AND 100", name="fraud_score_range"),
        CheckConstraint("location_country ~ '^[A-Z]{2}$'", name="location_country_iso_3166"),
        CheckConstraint(
            "(idempotency_key IS NULL) = (request_hash IS NULL) "
            "AND (idempotency_key IS NULL) = (response_body IS NULL) "
            "AND (response_body IS NULL) = (response_status IS NULL)",
            name="idempotency_fields_together",
        ),
        # The correctness guarantee of idempotency: holds even if Redis loses every key.
        UniqueConstraint("initiated_by", "idempotency_key"),
        Index("ix_transactions_source_account_id_created_at", "source_account_id", "created_at"),
        # Keyset pagination of "my transfers": (created_at, id) is a total order.
        Index("ix_transactions_initiated_by_created_at", "initiated_by", "created_at", "id"),
        # Serves the new-recipient rule: has this user ever paid this account before?
        Index(
            "ix_transactions_initiated_by_destination_account_id",
            "initiated_by",
            "destination_account_id",
        ),
        # Serves the hold-expiry job: only the (few) transfers still held for review.
        Index(
            "ix_transactions_flagged_created_at",
            "created_at",
            postgresql_where=text("status = 'FLAGGED'"),
        ),
    )

    type: Mapped[TransactionType] = mapped_column(Enum(TransactionType, name="transaction_type"))
    status: Mapped[TransactionStatus] = mapped_column(
        Enum(TransactionStatus, name="transaction_status")
    )
    amount: Mapped[Decimal] = mapped_column(MONEY)
    currency: Mapped[str] = mapped_column(CHAR(3))
    source_account_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("accounts.id", ondelete="RESTRICT")
    )
    destination_account_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("accounts.id", ondelete="RESTRICT"), index=True
    )
    initiated_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    reference: Mapped[str | None] = mapped_column(String(140))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now()
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    idempotency_key: Mapped[str | None] = mapped_column(String(255))
    request_hash: Mapped[str | None] = mapped_column(CHAR(64))  # SHA-256 hex of the payload
    response_status: Mapped[int | None] = mapped_column(SmallInteger)
    # json, not jsonb: jsonb reorders keys, json keeps the text verbatim, so a replay
    # from the database is byte-for-byte the first response.
    response_body: Mapped[dict[str, Any] | None] = mapped_column(JSON)

    fraud_score: Mapped[int] = mapped_column(SmallInteger, default=0, server_default=text("0"))
    # The engine's verdict when the transfer was created (status may change on review).
    fraud_decision: Mapped[FraudOutcome | None] = mapped_column(
        Enum(FraudOutcome, name="fraud_outcome")
    )
    # Every rule result, including rules that did not fire or failed (staff-only view).
    fraud_evaluation: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    failure_reason: Mapped[str | None] = mapped_column(String(64))
    location_country: Mapped[str | None] = mapped_column(CHAR(2))
    ip_address: Mapped[IPv4Address | IPv6Address | None] = mapped_column(INET)
    device_id: Mapped[str | None] = mapped_column(String(128))
