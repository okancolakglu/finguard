"""Runs the enabled rules and turns their scores into a decision (ADR-0015, ADR-0016)."""

from collections.abc import Sequence

import structlog

from app.core import metrics
from app.core.config import Settings
from app.services.fraud.base import (
    MAX_SCORE,
    FraudContext,
    FraudDecision,
    FraudRule,
    RuleResult,
    decide,
)

logger = structlog.get_logger(__name__)


class FraudEngine:
    def __init__(self, rules: Sequence[FraudRule], settings: Settings) -> None:
        self._rules = tuple(rules)
        self._settings = settings

    @property
    def rules(self) -> tuple[FraudRule, ...]:
        return self._rules

    async def evaluate(self, ctx: FraudContext) -> FraudDecision:
        results = tuple([await self._run(rule, ctx) for rule in self._rules])
        for result in results:
            if "rule_error" in result.details:
                metrics.FRAUD_RULE_ERRORS.labels(rule=result.code).inc()
        score = min(MAX_SCORE, sum(result.score for result in results if result.triggered))
        return FraudDecision(score=score, decision=decide(score, self._settings), results=results)

    @staticmethod
    async def _run(rule: FraudRule, ctx: FraudContext) -> RuleResult:
        """Fail-open per rule: a broken rule must not block or fail the transfer.

        DB reads run in a SAVEPOINT, so a failed query cannot abort the money transaction.
        """
        try:
            return await rule.evaluate(ctx)
        except Exception as exc:  # noqa: BLE001 - deliberate isolation of rule failures
            logger.warning("fraud_rule_failed", rule=rule.code, error=type(exc).__name__)
            return rule.miss(rule_error=type(exc).__name__)
