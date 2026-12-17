from datetime import timedelta
from decimal import Decimal

import pytest

from app.services.fraud.base import LocationSignals, StatsSnapshot
from app.services.fraud.rules.amount_anomaly import AmountAnomalyRule
from app.services.fraud.rules.multi_location import MultiLocationRule
from app.services.fraud.rules.new_recipient import NewRecipientLargeAmountRule
from app.services.fraud.rules.velocity import VelocityRule
from app.services.fraud.stats import welford_step
from tests.unit.fraud_support import CALLER, DESTINATION, NOW, SOURCE, FakeReads, make_ctx

# ---------------------------------------------------------------- velocity


@pytest.mark.parametrize(("recent", "triggered"), [(0, False), (4, False), (5, True), (9, True)])
async def test_velocity_fires_from_the_sixth_transfer_in_the_window(
    recent: int, *, triggered: bool
) -> None:
    rule = VelocityRule(max_transfers=5, window=timedelta(minutes=5), weight=45)
    reads = FakeReads(recent_transfers=recent)

    result = await rule.evaluate(make_ctx(reads=reads))

    assert result.triggered is triggered
    assert result.score == (45 if triggered else 0)
    assert result.details == {"recent_transfers": recent, "max_transfers": 5, "window_seconds": 300}
    # The window is anchored on the injected clock, not on wall-clock time.
    assert reads.calls == [("count_transfers_since", (SOURCE, NOW - timedelta(minutes=5)))]


# ---------------------------------------------------------------- multi-location


@pytest.mark.parametrize(
    ("countries", "networks", "triggered"),
    [(3, 0, False), (4, 0, True), (0, 3, False), (1, 4, True), (3, 3, False)],
)
async def test_multi_location_counts_countries_or_networks(
    countries: int, networks: int, *, triggered: bool
) -> None:
    rule = MultiLocationRule(max_distinct=3, weight=50)
    signals = LocationSignals(True, distinct_countries=countries, distinct_networks=networks)

    result = await rule.evaluate(make_ctx(location=signals))

    assert result.triggered is triggered


async def test_multi_location_is_skipped_without_signals() -> None:
    rule = MultiLocationRule(max_distinct=3, weight=50)

    result = await rule.evaluate(
        make_ctx(location=LocationSignals.unavailable("redis_unavailable"))
    )

    assert (result.triggered, result.score) == (False, 0)
    assert result.details == {"rule_error": "redis_unavailable"}


# ---------------------------------------------------------------- amount anomaly


def _history(*amounts: str) -> StatsSnapshot:
    snapshot = StatsSnapshot()
    for amount in amounts:
        snapshot = welford_step(snapshot, Decimal(amount))
    return snapshot


def _amount_rule() -> AmountAnomalyRule:
    return AmountAnomalyRule(
        multiplier=Decimal(5),
        min_history=5,
        zscore_min_history=10,
        zscore_threshold=Decimal(3),
        weight=45,
    )


async def test_amount_rule_needs_enough_history() -> None:
    result = await _amount_rule().evaluate(make_ctx("10000", stats=_history(*["100"] * 4)))

    assert not result.triggered
    assert result.details == {"reason": "insufficient_history", "tx_count": 4}


@pytest.mark.parametrize(("amount", "triggered"), [("500", False), ("500.0001", True)])
async def test_amount_rule_fires_strictly_above_five_times_the_mean(
    amount: str, *, triggered: bool
) -> None:
    result = await _amount_rule().evaluate(make_ctx(amount, stats=_history(*["100"] * 5)))

    assert result.triggered is triggered


async def test_z_score_only_applies_from_ten_transactions() -> None:
    # mean 100, sample stddev ~10.54: 140 is ~3.8 sigma but only 1.4x the mean.
    nine = _history("90", "110", "100", "90", "110", "100", "90", "110", "100")
    ten = welford_step(nine, Decimal(100))

    early = await _amount_rule().evaluate(make_ctx("140", stats=nine))
    late = await _amount_rule().evaluate(make_ctx("140", stats=ten))

    assert not early.triggered
    assert early.details["z_score"] is None
    assert late.triggered
    assert Decimal(late.details["z_score"]) > 3


async def test_z_score_is_skipped_when_history_has_no_spread() -> None:
    flat = _history(*["100"] * 12)

    result = await _amount_rule().evaluate(make_ctx("101", stats=flat))

    assert not result.triggered
    assert result.details["z_score"] is None


# ---------------------------------------------------------------- new recipient


@pytest.mark.parametrize(
    ("amount", "paid_before", "triggered", "queried"),
    [
        ("5000", False, False, False),  # at the threshold: not "above", no DB read
        ("5000.0001", False, True, True),
        ("9000", True, False, True),
    ],
)
async def test_new_recipient_large_amount(
    amount: str, *, paid_before: bool, triggered: bool, queried: bool
) -> None:
    rule = NewRecipientLargeAmountRule(threshold=Decimal(5000), weight=40)
    reads = FakeReads(paid_before=paid_before)

    result = await rule.evaluate(make_ctx(amount, reads=reads))

    assert result.triggered is triggered
    assert bool(reads.calls) is queried
    if queried:
        assert reads.calls == [("has_completed_transfer", (CALLER, DESTINATION))]
