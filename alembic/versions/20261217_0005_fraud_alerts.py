"""fraud: alerts table, engine verdict and rule breakdown on transactions

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-17 14:00:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

fraud_outcome = postgresql.ENUM(
    "APPROVED", "FLAGGED", "REJECTED", name="fraud_outcome", create_type=False
)
alert_review_status = postgresql.ENUM(
    "OPEN", "CONFIRMED", "DISMISSED", name="alert_review_status", create_type=False
)


def upgrade() -> None:
    fraud_outcome.create(op.get_bind())
    alert_review_status.create(op.get_bind())

    op.add_column("transactions", sa.Column("fraud_decision", fraud_outcome, nullable=True))
    op.add_column(
        "transactions",
        sa.Column("fraud_evaluation", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )
    op.create_index(
        "ix_transactions_initiated_by_destination_account_id",
        "transactions",
        ["initiated_by", "destination_account_id"],
    )

    op.create_table(
        "fraud_alerts",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("transaction_id", sa.Uuid(), nullable=False),
        sa.Column("rule_code", sa.String(length=64), nullable=False),
        sa.Column("score", sa.SmallInteger(), nullable=False),
        sa.Column(
            "details",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("review_status", alert_review_status, server_default="OPEN", nullable=False),
        sa.Column("reviewed_by", sa.Uuid(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("review_note", sa.String(length=500), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("score BETWEEN 0 AND 100", name=op.f("ck_fraud_alerts_score_range")),
        sa.CheckConstraint(
            "(review_status = 'OPEN') = (reviewed_at IS NULL) "
            "AND (reviewed_at IS NULL) = (reviewed_by IS NULL)",
            name=op.f("ck_fraud_alerts_review_fields_together"),
        ),
        sa.ForeignKeyConstraint(
            ["transaction_id"],
            ["transactions.id"],
            name=op.f("fk_fraud_alerts_transaction_id_transactions"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["reviewed_by"],
            ["users.id"],
            name=op.f("fk_fraud_alerts_reviewed_by_users"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_fraud_alerts")),
    )
    op.create_index(op.f("ix_fraud_alerts_transaction_id"), "fraud_alerts", ["transaction_id"])
    op.create_index(
        "ix_fraud_alerts_review_status_created_at",
        "fraud_alerts",
        ["review_status", "created_at", "id"],
    )
    op.create_index(
        "ix_fraud_alerts_rule_code_created_at", "fraud_alerts", ["rule_code", "created_at"]
    )


def downgrade() -> None:
    op.drop_table("fraud_alerts")
    op.drop_index("ix_transactions_initiated_by_destination_account_id", table_name="transactions")
    op.drop_column("transactions", "fraud_evaluation")
    op.drop_column("transactions", "fraud_decision")
    alert_review_status.drop(op.get_bind())
    fraud_outcome.drop(op.get_bind())
