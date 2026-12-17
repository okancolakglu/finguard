"""hold expiry: EXPIRED alert status, system-closed alerts, index of held transfers

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-17 18:00:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_CONSTRAINT = "ck_fraud_alerts_review_fields_together"


def upgrade() -> None:
    # A new enum value cannot be used in the transaction that adds it.
    with op.get_context().autocommit_block():
        op.execute("ALTER TYPE alert_review_status ADD VALUE IF NOT EXISTS 'EXPIRED'")

    op.drop_constraint(op.f(_CONSTRAINT), "fraud_alerts", type_="check")
    op.create_check_constraint(
        op.f(_CONSTRAINT),
        "fraud_alerts",
        "(review_status = 'OPEN') = (reviewed_at IS NULL) "
        "AND (reviewed_by IS NULL) = (review_status IN ('OPEN', 'EXPIRED'))",
    )
    op.create_index(
        "ix_transactions_flagged_created_at",
        "transactions",
        ["created_at"],
        postgresql_where=sa.text("status = 'FLAGGED'"),
    )


def downgrade() -> None:
    op.drop_index("ix_transactions_flagged_created_at", table_name="transactions")
    op.drop_constraint(op.f(_CONSTRAINT), "fraud_alerts", type_="check")
    # PostgreSQL cannot drop an enum value: rebuild the type without EXPIRED. Expired
    # alerts go back to OPEN (their transfers stay REJECTED with reason HOLD_EXPIRED).
    op.execute(
        "UPDATE fraud_alerts SET review_status = 'OPEN', reviewed_at = NULL, "
        "review_note = NULL WHERE review_status = 'EXPIRED'"
    )
    op.execute("ALTER TABLE fraud_alerts ALTER COLUMN review_status DROP DEFAULT")
    op.execute("ALTER TYPE alert_review_status RENAME TO alert_review_status_old")
    op.execute("CREATE TYPE alert_review_status AS ENUM ('OPEN', 'CONFIRMED', 'DISMISSED')")
    op.execute(
        "ALTER TABLE fraud_alerts ALTER COLUMN review_status TYPE alert_review_status "
        "USING review_status::text::alert_review_status"
    )
    op.execute("ALTER TABLE fraud_alerts ALTER COLUMN review_status SET DEFAULT 'OPEN'")
    op.execute("DROP TYPE alert_review_status_old")
    op.create_check_constraint(
        op.f(_CONSTRAINT),
        "fraud_alerts",
        "(review_status = 'OPEN') = (reviewed_at IS NULL) "
        "AND (reviewed_at IS NULL) = (reviewed_by IS NULL)",
    )
