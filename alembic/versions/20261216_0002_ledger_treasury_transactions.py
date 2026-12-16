"""ledger: treasury accounts, account stats, transactions, append-only ledger entries

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-16 15:00:00+00:00
"""

import uuid
from collections.abc import Sequence
from datetime import datetime

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

MONEY = sa.Numeric(precision=19, scale=4)
transaction_type = postgresql.ENUM(
    "TRANSFER", "DEPOSIT", name="transaction_type", create_type=False
)
transaction_status = postgresql.ENUM(
    "PENDING", "COMPLETED", "FLAGGED", "REJECTED", "FAILED",
    name="transaction_status",
    create_type=False,
)  # fmt: skip
ledger_direction = postgresql.ENUM("DEBIT", "CREDIT", name="ledger_direction", create_type=False)

# Reusable: any append-only table attaches a trigger calling this function.
REJECT_MUTATION_FUNCTION = """
CREATE FUNCTION reject_row_mutation() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION '% is append-only: % is not allowed', TG_TABLE_NAME, TG_OP
        USING ERRCODE = 'integrity_constraint_violation';
END;
$$;
"""


def _id_column() -> sa.Column[uuid.UUID]:
    return sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False)


def _created_at() -> sa.Column[datetime]:
    return sa.Column(
        "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
    )


def _upgrade_accounts_for_treasury() -> None:
    # PG >= 12 allows ADD VALUE inside a transaction (the value is unused in this migration).
    op.execute("ALTER TYPE account_status ADD VALUE IF NOT EXISTS 'CLOSED'")
    op.add_column(
        "accounts",
        sa.Column("is_system", sa.Boolean(), server_default=sa.text("false"), nullable=False),
    )
    op.alter_column("accounts", "owner_id", existing_type=sa.Uuid(), nullable=True)
    op.drop_constraint(op.f("ck_accounts_balance_non_negative"), "accounts", type_="check")
    op.drop_constraint(op.f("ck_accounts_held_amount_within_balance"), "accounts", type_="check")
    op.create_check_constraint(
        op.f("ck_accounts_balance_non_negative"), "accounts", "is_system OR balance >= 0"
    )
    op.create_check_constraint(
        op.f("ck_accounts_held_amount_within_balance"),
        "accounts",
        "is_system OR held_amount <= balance",
    )
    op.create_check_constraint(
        op.f("ck_accounts_system_accounts_have_no_owner"),
        "accounts",
        "is_system = (owner_id IS NULL)",
    )
    op.create_index(
        "uq_accounts_system_currency",
        "accounts",
        ["currency"],
        unique=True,
        postgresql_where=sa.text("is_system"),
    )


def _create_account_stats() -> None:
    op.create_table(
        "account_stats",
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("tx_count", sa.BigInteger(), server_default=sa.text("0"), nullable=False),
        sa.Column("mean_amount", sa.Numeric(), server_default=sa.text("0"), nullable=False),
        sa.Column("m2", sa.Numeric(), server_default=sa.text("0"), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("tx_count >= 0", name=op.f("ck_account_stats_tx_count_non_negative")),
        sa.CheckConstraint("m2 >= 0", name=op.f("ck_account_stats_m2_non_negative")),
        sa.ForeignKeyConstraint(
            ["account_id"],
            ["accounts.id"],
            name=op.f("fk_account_stats_account_id_accounts"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("account_id", name=op.f("pk_account_stats")),
    )
    # Backfill: every existing customer account gets its stats row.
    op.execute("INSERT INTO account_stats (account_id) SELECT id FROM accounts WHERE NOT is_system")


def _create_transactions() -> None:
    transaction_type.create(op.get_bind())
    transaction_status.create(op.get_bind())
    op.create_table(
        "transactions",
        _id_column(),
        sa.Column("type", transaction_type, nullable=False),
        sa.Column("status", transaction_status, nullable=False),
        sa.Column("amount", MONEY, nullable=False),
        sa.Column("currency", sa.CHAR(length=3), nullable=False),
        sa.Column("source_account_id", sa.Uuid(), nullable=True),
        sa.Column("destination_account_id", sa.Uuid(), nullable=False),
        sa.Column("initiated_by", sa.Uuid(), nullable=False),
        sa.Column("reference", sa.String(length=140), nullable=True),
        _created_at(),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("amount > 0", name=op.f("ck_transactions_amount_positive")),
        sa.CheckConstraint(
            "currency ~ '^[A-Z]{3}$'", name=op.f("ck_transactions_currency_iso_4217")
        ),
        sa.CheckConstraint(
            "source_account_id IS DISTINCT FROM destination_account_id",
            name=op.f("ck_transactions_distinct_accounts"),
        ),
        sa.ForeignKeyConstraint(
            ["source_account_id"],
            ["accounts.id"],
            name=op.f("fk_transactions_source_account_id_accounts"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["destination_account_id"],
            ["accounts.id"],
            name=op.f("fk_transactions_destination_account_id_accounts"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["initiated_by"],
            ["users.id"],
            name=op.f("fk_transactions_initiated_by_users"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_transactions")),
    )
    for column in ("source_account_id", "destination_account_id", "initiated_by"):
        op.create_index(op.f(f"ix_transactions_{column}"), "transactions", [column])


def _create_ledger_entries() -> None:
    ledger_direction.create(op.get_bind())
    op.create_table(
        "ledger_entries",
        _id_column(),
        sa.Column("transaction_id", sa.Uuid(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("entry_seq", sa.BigInteger(), nullable=False),
        sa.Column("direction", ledger_direction, nullable=False),
        sa.Column("amount", MONEY, nullable=False),
        sa.Column("balance_after", MONEY, nullable=False),
        _created_at(),
        sa.CheckConstraint("amount > 0", name=op.f("ck_ledger_entries_amount_positive")),
        sa.CheckConstraint("entry_seq > 0", name=op.f("ck_ledger_entries_entry_seq_positive")),
        sa.ForeignKeyConstraint(
            ["transaction_id"],
            ["transactions.id"],
            name=op.f("fk_ledger_entries_transaction_id_transactions"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["account_id"],
            ["accounts.id"],
            name=op.f("fk_ledger_entries_account_id_accounts"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ledger_entries")),
        sa.UniqueConstraint(
            "account_id", "entry_seq", name=op.f("uq_ledger_entries_account_id_entry_seq")
        ),
    )
    op.create_index(op.f("ix_ledger_entries_transaction_id"), "ledger_entries", ["transaction_id"])
    op.execute(REJECT_MUTATION_FUNCTION)
    op.execute(
        "CREATE TRIGGER ledger_entries_append_only BEFORE UPDATE OR DELETE ON ledger_entries "
        "FOR EACH ROW EXECUTE FUNCTION reject_row_mutation()"
    )


def upgrade() -> None:
    _upgrade_accounts_for_treasury()
    _create_account_stats()
    _create_transactions()
    _create_ledger_entries()


def downgrade() -> None:
    op.execute("DROP TRIGGER ledger_entries_append_only ON ledger_entries")
    op.execute("DROP FUNCTION reject_row_mutation()")
    op.drop_table("ledger_entries")
    op.drop_table("transactions")
    op.drop_table("account_stats")
    for enum in (ledger_direction, transaction_status, transaction_type):
        enum.drop(op.get_bind())

    # Treasury accounts cannot exist in the 0001 schema.
    op.execute("DELETE FROM accounts WHERE is_system")
    op.drop_index("uq_accounts_system_currency", table_name="accounts")
    op.drop_constraint(op.f("ck_accounts_system_accounts_have_no_owner"), "accounts", type_="check")
    op.drop_constraint(op.f("ck_accounts_held_amount_within_balance"), "accounts", type_="check")
    op.drop_constraint(op.f("ck_accounts_balance_non_negative"), "accounts", type_="check")
    op.create_check_constraint(op.f("ck_accounts_balance_non_negative"), "accounts", "balance >= 0")
    op.create_check_constraint(
        op.f("ck_accounts_held_amount_within_balance"), "accounts", "held_amount <= balance"
    )
    op.alter_column("accounts", "owner_id", existing_type=sa.Uuid(), nullable=False)
    op.drop_column("accounts", "is_system")

    # Postgres cannot drop an enum value: rebuild the type without CLOSED.
    op.execute("UPDATE accounts SET status = 'FROZEN' WHERE status = 'CLOSED'")
    op.execute("ALTER TYPE account_status RENAME TO account_status_old")
    op.execute("CREATE TYPE account_status AS ENUM ('ACTIVE', 'FROZEN')")
    op.execute("ALTER TABLE accounts ALTER COLUMN status DROP DEFAULT")
    op.execute(
        "ALTER TABLE accounts ALTER COLUMN status TYPE account_status "
        "USING status::text::account_status"
    )
    op.execute("ALTER TABLE accounts ALTER COLUMN status SET DEFAULT 'ACTIVE'")
    op.execute("DROP TYPE account_status_old")
