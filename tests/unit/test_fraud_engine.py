import itertools
from decimal import Decimal

import pytest
import structlog
from prometheus_client import REGISTRY

from app.core.config import Settings
from app.models.enums import FraudOutcome
from app.services.fraud import engine as engine_module
from app.services.fraud.base import (
    FraudContext,
    FraudRule,
    LocationSignals,
    RuleResult,
    StatsSnapshot,
    decide,
)
from app.services.fraud.engine import FraudEngine
from app.services.fraud.registry import build_fraud_engine, build_rules
from app.services.fraud.stats import welford_step
from tests.unit.conftest import make_settings
from tests.unit.fraud_support import FakeReads, make_ctx


class FixedRule(FraudRule):
    def __init__(self, code: str, weight: int, *, fires: bool = True) -> None:
        super().__init__(weight)
        self.code = code  # type: ignore[misc]
        self._fires = fires

    async def evaluate(self, ctx: FraudContext) -> RuleResult:
        del ctx
        return self.hit() if self._fires else self.miss()


class BrokenRule(FraudRule):
    code = "BROKEN"

    async def evaluate(self, ctx: FraudContext) -> RuleResult:
        del ctx
        raise ZeroDivisionError


@pytest.mark.parametrize(
    ("score", "outcome"),
    [
        (0, FraudOutcome.APPROVED),
        (39, FraudOutcome.APPROVED),
        (40, FraudOutcome.FLAGGED),
        (79, FraudOutcome.FLAGGED),
        (80, FraudOutcome.REJECTED),
        (100, FraudOutcome.REJECTED),
    ],
)
def test_thresholds_from_settings_decide_the_outcome(
    settings: Settings, score: int, outcome: FraudOutcome
) -> None:
    assert decide(score, settings) is outcome


async def test_scores_of_triggered_rules_are_summed(settings: Settings) -> None:
    engine = FraudEngine(
        [FixedRule("A", 30), FixedRule("B", 25), FixedRule("C", 99, fires=False)], settings
    )

    decision = await engine.evaluate(make_ctx())

    assert (decision.score, decision.decision) == (55, FraudOutcome.FLAGGED)
    assert [result.code for result in decision.triggered] == ["A", "B"]
    assert len(decision.results) == 3


async def test_total_score_is_capped_at_100(settings: Settings) -> None:
    engine = FraudEngine([FixedRule("A", 70), FixedRule("B", 70)], settings)

    decision = await engine.evaluate(make_ctx())

    assert (decision.score, decision.decision) == (100, FraudOutcome.REJECTED)


async def test_a_failing_rule_fails_open_and_says_so(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    engine = FraudEngine([BrokenRule(90), FixedRule("A", 10)], settings)
    # The app caches loggers on first use; a fresh one binds to the capture config below.
    monkeypatch.setattr(engine_module, "logger", structlog.get_logger(engine_module.__name__))

    with structlog.testing.capture_logs() as logs:
        decision = await engine.evaluate(make_ctx())

    broken = decision.results[0]
    assert (broken.code, broken.triggered, broken.score) == ("BROKEN", False, 0)
    assert broken.details == {"rule_error": "ZeroDivisionError"}
    assert (decision.score, decision.decision) == (10, FraudOutcome.APPROVED)
    assert logs[0]["event"] == "fraud_rule_failed"


def test_disabled_rules_are_not_built() -> None:
    settings = make_settings(fraud_velocity_enabled=False, fraud_location_enabled=False)

    assert [rule.code for rule in build_rules(settings)] == [
        "AMOUNT_ANOMALY",
        "NEW_RECIPIENT_LARGE_AMOUNT",
    ]


def _ctx_triggering(codes: set[str]) -> FraudContext:
    """A context in which exactly the default rules named in ``codes`` fire."""
    history = StatsSnapshot()
    for _ in range(5):
        history = welford_step(history, Decimal(1000))
    amount = "6000" if codes & {"AMOUNT_ANOMALY", "NEW_RECIPIENT_LARGE_AMOUNT"} else "100"
    if "AMOUNT_ANOMALY" not in codes:
        history = StatsSnapshot()  # no history: the amount rule cannot fire
    if "NEW_RECIPIENT_LARGE_AMOUNT" not in codes and amount == "6000":
        reads = FakeReads(paid_before=True)
    else:
        reads = FakeReads()
    reads.recent_transfers = 5 if "VELOCITY" in codes else 0
    distinct = 4 if "MULTI_LOCATION" in codes else 1
    return make_ctx(
        amount,
        reads=reads,
        stats=history,
        location=LocationSignals(True, distinct_countries=distinct),
    )


RULES = ["VELOCITY", "MULTI_LOCATION", "AMOUNT_ANOMALY", "NEW_RECIPIENT_LARGE_AMOUNT"]


@pytest.mark.parametrize(
    "codes",
    [set(c) for n in range(len(RULES) + 1) for c in itertools.combinations(RULES, n)],
    ids=lambda codes: "+".join(sorted(codes)) or "none",
)
async def test_default_weight_table(settings: Settings, codes: set[str]) -> None:
    """README: no rule -> APPROVED, any single rule -> FLAGGED, any two -> REJECTED."""
    decision = await build_fraud_engine(settings).evaluate(_ctx_triggering(codes))

    assert {result.code for result in decision.triggered} == codes
    by_hits = {0: FraudOutcome.APPROVED, 1: FraudOutcome.FLAGGED}
    assert decision.decision is by_hits.get(len(codes), FraudOutcome.REJECTED)


async def test_rule_errors_are_counted_per_rule(settings: Settings) -> None:
    before = REGISTRY.get_sample_value("finguard_fraud_rule_errors_total", {"rule": "BROKEN"}) or 0
    engine = FraudEngine([BrokenRule(90), FixedRule("A", 10)], settings)

    await engine.evaluate(make_ctx())

    after = REGISTRY.get_sample_value("finguard_fraud_rule_errors_total", {"rule": "BROKEN"})
    assert after == before + 1
