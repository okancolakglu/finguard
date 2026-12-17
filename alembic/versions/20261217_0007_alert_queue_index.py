"""index for the unfiltered fraud alert queue (newest first)

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-17 20:00:00+00:00
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_index("ix_fraud_alerts_created_at_id", "fraud_alerts", ["created_at", "id"])


def downgrade() -> None:
    op.drop_index("ix_fraud_alerts_created_at_id", table_name="fraud_alerts")
