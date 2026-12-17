import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    SmallInteger,
    String,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, UUIDPrimaryKeyMixin, utcnow
from app.models.enums import AlertReviewStatus


class FraudAlert(UUIDPrimaryKeyMixin, Base):
    """One triggered rule of a FLAGGED or REJECTED transfer, for analyst triage (ADR-0018)."""

    __tablename__ = "fraud_alerts"
    __table_args__ = (
        CheckConstraint("score BETWEEN 0 AND 100", name="score_range"),
        # Closed alerts have a closing time; only analyst decisions have a reviewer
        # (EXPIRED is closed by the system).
        CheckConstraint(
            "(review_status = 'OPEN') = (reviewed_at IS NULL) "
            "AND (reviewed_by IS NULL) = (review_status IN ('OPEN', 'EXPIRED'))",
            name="review_fields_together",
        ),
        Index("ix_fraud_alerts_review_status_created_at", "review_status", "created_at", "id"),
        # The unfiltered queue, newest first (keyset on created_at, id).
        Index("ix_fraud_alerts_created_at_id", "created_at", "id"),
        Index("ix_fraud_alerts_rule_code_created_at", "rule_code", "created_at"),
    )

    transaction_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("transactions.id", ondelete="RESTRICT"), index=True
    )
    rule_code: Mapped[str] = mapped_column(String(64))
    score: Mapped[int] = mapped_column(SmallInteger)
    details: Mapped[dict[str, Any]] = mapped_column(
        JSONB, default=dict, server_default=text("'{}'::jsonb")
    )
    review_status: Mapped[AlertReviewStatus] = mapped_column(
        Enum(AlertReviewStatus, name="alert_review_status"),
        default=AlertReviewStatus.OPEN,
        server_default=AlertReviewStatus.OPEN.value,
    )
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT")
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    review_note: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now()
    )
