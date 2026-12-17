import random
import statistics
from decimal import Decimal

import pytest

from app.models.account_stats import AccountStats
from app.services.fraud.base import StatsSnapshot
from app.services.fraud.stats import record_completed_amount, snapshot_of, welford_step

TOLERANCE = Decimal("1e-15")


def _fold(values: list[Decimal]) -> StatsSnapshot:
    snapshot = StatsSnapshot()
    for value in values:
        snapshot = welford_step(snapshot, value)
    return snapshot


@pytest.mark.parametrize("seed", range(5))
def test_matches_the_statistics_module(seed: int) -> None:
    rng = random.Random(seed)  # noqa: S311 - reproducible test data, not cryptography
    values = [Decimal(rng.randint(1, 10_000_000)) / 100 for _ in range(rng.randint(2, 300))]

    snapshot = _fold(values)

    assert snapshot.tx_count == len(values)
    assert abs(snapshot.mean - statistics.mean(values)) < TOLERANCE
    assert snapshot.variance is not None
    assert (
        abs(snapshot.variance - statistics.variance(values)) / statistics.variance(values)
        < TOLERANCE
    )


def test_is_stable_for_large_values_with_a_tiny_spread() -> None:
    # The naive sum-of-squares formula loses everything here; Welford keeps it.
    values = [Decimal("1000000000.0001"), Decimal("1000000000.0002"), Decimal("1000000000.0003")]

    assert _fold(values).variance == statistics.variance(values)


def test_no_variance_below_two_samples() -> None:
    assert StatsSnapshot().variance is None
    assert _fold([Decimal(5)]).variance is None
    assert _fold([Decimal(5)]).stddev is None


def test_recording_updates_the_orm_row_in_place() -> None:
    stats = AccountStats(tx_count=0, mean_amount=Decimal(0), m2=Decimal(0))

    for amount in ("100", "200", "300"):
        record_completed_amount(stats, Decimal(amount))

    assert snapshot_of(stats) == _fold([Decimal(100), Decimal(200), Decimal(300)])
    assert stats.mean_amount == 200
    assert snapshot_of(None) == StatsSnapshot()
