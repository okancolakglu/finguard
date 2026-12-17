"""Welford's online algorithm for the per-account amount baseline (ADR-0015).

One pass, O(1) memory, numerically stable: no need to re-read the history, and no
catastrophic cancellation from the naive sum-of-squares formula.
"""

from decimal import Decimal

from app.models.account_stats import AccountStats
from app.services.fraud.base import StatsSnapshot


def welford_step(snapshot: StatsSnapshot, value: Decimal) -> StatsSnapshot:
    count = snapshot.tx_count + 1
    delta = value - snapshot.mean
    mean = snapshot.mean + delta / count
    m2 = snapshot.m2 + delta * (value - mean)
    return StatsSnapshot(tx_count=count, mean=mean, m2=m2)


def snapshot_of(stats: AccountStats | None) -> StatsSnapshot:
    if stats is None:
        return StatsSnapshot()
    return StatsSnapshot(stats.tx_count, Decimal(stats.mean_amount), Decimal(stats.m2))


def record_completed_amount(stats: AccountStats, amount: Decimal) -> None:
    """Fold a completed outgoing amount in. Caller holds the source account lock."""
    updated = welford_step(snapshot_of(stats), amount)
    stats.tx_count, stats.mean_amount, stats.m2 = updated.tx_count, updated.mean, updated.m2
