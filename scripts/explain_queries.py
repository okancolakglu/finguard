"""EXPLAIN (ANALYZE, BUFFERS) of the hot queries, built by the same repository code the
API uses. Run against the compose database with `make explain`.

Everything runs in one transaction that is rolled back: the synthetic fraud alerts
inserted to give the alert queue a realistic size never persist, and the FOR UPDATE
locks are released at the end.
"""

import asyncio
from datetime import timedelta
from typing import Any

from sqlalchemy import Select, text
from sqlalchemy.ext.asyncio import AsyncConnection

from app.core.config import get_settings
from app.db.session import create_engine
from app.models.enums import AlertReviewStatus
from app.repositories.account import AccountRepository
from app.repositories.fraud import AlertFilter, FraudAlertRepository, FraudReadRepository
from app.repositories.ledger import LedgerRepository

SYNTHETIC_ALERTS = 50_000


def render(connection: AsyncConnection, query: Select[Any]) -> str:
    compiled = query.compile(dialect=connection.dialect, compile_kwargs={"literal_binds": True})
    return str(compiled)


async def one(connection: AsyncConnection, sql: str) -> Any:
    return (await connection.execute(text(sql))).one()


async def explain(connection: AsyncConnection, title: str, query: Select[Any]) -> None:
    rows = await connection.execute(text(f"EXPLAIN (ANALYZE, BUFFERS) {render(connection, query)}"))
    print(f"\n## {title}\n")
    print("\n".join(row[0] for row in rows))


async def main() -> None:
    engine = create_engine(get_settings())
    async with engine.connect() as connection:
        await connection.execute(text("ANALYZE"))
        await connection.commit()

        hot = await one(
            connection,
            "SELECT account_id, count(*) AS n FROM ledger_entries "
            "GROUP BY account_id ORDER BY n DESC LIMIT 1",
        )
        busy = await one(
            connection,
            "SELECT source_account_id, initiated_by, destination_account_id, "
            "max(created_at) AS last FROM transactions WHERE type = 'TRANSFER' "
            "GROUP BY 1, 2, 3 ORDER BY count(*) DESC LIMIT 1",
        )
        sizes = await one(
            connection,
            "SELECT (SELECT count(*) FROM transactions), (SELECT count(*) FROM ledger_entries)",
        )
        print(f"# Data: {sizes[0]} transactions, {sizes[1]} ledger entries")
        print(f"# Hot account ledger entries: {hot.n}")

        await connection.commit()  # end the read-only autobegun transaction
        transaction = await connection.begin()
        try:
            await connection.execute(
                text(
                    "INSERT INTO fraud_alerts (transaction_id, rule_code, score, details, "
                    "created_at) SELECT t.id, (ARRAY['VELOCITY','MULTI_LOCATION',"
                    "'AMOUNT_ANOMALY'])[1 + (g % 3)], 45, '{}'::jsonb, "
                    "now() - (g || ' seconds')::interval FROM generate_series(1, :n) g "
                    "JOIN LATERAL (SELECT id FROM transactions OFFSET (g % 1000) LIMIT 1) t "
                    "ON true"
                ),
                {"n": SYNTHETIC_ALERTS},
            )
            await connection.execute(
                text(
                    "UPDATE fraud_alerts SET review_status = 'DISMISSED', reviewed_at = now(), "
                    "reviewed_by = (SELECT initiated_by FROM transactions LIMIT 1) "
                    "WHERE random() < 0.9"
                )
            )
            await connection.execute(text("ANALYZE fraud_alerts"))
            print(f"# Synthetic fraud alerts (rolled back): {SYNTHETIC_ALERTS}, ~10% OPEN")

            await explain(
                connection,
                "Ordered account lock (both accounts of a transfer)",
                AccountRepository.lock_query([busy.source_account_id, hot.account_id]),
            )
            await explain(
                connection,
                "Velocity rule: transfers from one source in the last 5 minutes",
                FraudReadRepository.recent_transfers_query(
                    busy.source_account_id, busy.last - timedelta(minutes=5)
                ),
            )
            await explain(
                connection,
                "New-recipient rule: completed transfer to this destination before?",
                FraudReadRepository.completed_transfer_exists_query(
                    busy.initiated_by, busy.destination_account_id
                ),
            )
            await explain(
                connection,
                "Ledger page of the hottest account (first page, 50 rows)",
                LedgerRepository.page_query(hot.account_id, None, 50),
            )
            await explain(
                connection,
                "Analyst queue: OPEN alerts, newest first (50 rows)",
                FraudAlertRepository.page_query(
                    AlertFilter(review_status=AlertReviewStatus.OPEN), None, 50
                ),
            )
            await explain(
                connection,
                "All alerts, newest first (50 rows)",
                FraudAlertRepository.page_query(AlertFilter(), None, 50),
            )
        finally:
            await transaction.rollback()
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
