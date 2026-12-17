"""transactions: idempotency, stored response, fraud and client context columns

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-17 09:00:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _columns() -> tuple[sa.Column[object], ...]:
    return (
        sa.Column("idempotency_key", sa.String(length=255), nullable=True),
        sa.Column("request_hash", sa.CHAR(length=64), nullable=True),
        sa.Column("response_status", sa.SmallInteger(), nullable=True),
        sa.Column("response_body", postgresql.JSON(astext_type=sa.Text()), nullable=True),
        sa.Column("fraud_score", sa.SmallInteger(), server_default=sa.text("0"), nullable=False),
        sa.Column("failure_reason", sa.String(length=64), nullable=True),
        sa.Column("location_country", sa.CHAR(length=2), nullable=True),
        sa.Column("ip_address", postgresql.INET(), nullable=True),
        sa.Column("device_id", sa.String(length=128), nullable=True),
    )


_CHECKS = {
    "fraud_score_range": "fraud_score BETWEEN 0 AND 100",
    "location_country_iso_3166": "location_country ~ '^[A-Z]{2}$'",
    "idempotency_fields_together": (
        "(idempotency_key IS NULL) = (request_hash IS NULL) "
        "AND (idempotency_key IS NULL) = (response_body IS NULL) "
        "AND (response_body IS NULL) = (response_status IS NULL)"
    ),
}


def upgrade() -> None:
    for column in _columns():
        op.add_column("transactions", column)
    for name, condition in _CHECKS.items():
        op.create_check_constraint(op.f(f"ck_transactions_{name}"), "transactions", condition)
    op.create_unique_constraint(
        op.f("uq_transactions_initiated_by_idempotency_key"),
        "transactions",
        ["initiated_by", "idempotency_key"],
    )
    # Composite indexes replace the single-column ones (same leading column).
    op.drop_index(op.f("ix_transactions_source_account_id"), table_name="transactions")
    op.drop_index(op.f("ix_transactions_initiated_by"), table_name="transactions")
    op.create_index(
        "ix_transactions_source_account_id_created_at",
        "transactions",
        ["source_account_id", "created_at"],
    )
    op.create_index(
        "ix_transactions_initiated_by_created_at",
        "transactions",
        ["initiated_by", "created_at", "id"],
    )


def downgrade() -> None:
    op.drop_index("ix_transactions_initiated_by_created_at", table_name="transactions")
    op.drop_index("ix_transactions_source_account_id_created_at", table_name="transactions")
    op.create_index(op.f("ix_transactions_initiated_by"), "transactions", ["initiated_by"])
    op.create_index(
        op.f("ix_transactions_source_account_id"), "transactions", ["source_account_id"]
    )
    op.drop_constraint(
        op.f("uq_transactions_initiated_by_idempotency_key"), "transactions", type_="unique"
    )
    for name in _CHECKS:
        op.drop_constraint(op.f(f"ck_transactions_{name}"), "transactions", type_="check")
    for column in reversed(_columns()):
        op.drop_column("transactions", column.name)
