from app.services.fraud.base import FraudContext, FraudRule, RuleResult


class MultiLocationRule(FraudRule):
    """One user, many places at once: more distinct countries or /24 networks than allowed.

    Uses signals collected from Redis before the account locks (ADR-0017). Without them
    the rule is skipped and says why (fail-open, ADR-0016).
    """

    code = "MULTI_LOCATION"

    def __init__(self, *, max_distinct: int, weight: int) -> None:
        super().__init__(weight)
        self._max_distinct = max_distinct

    async def evaluate(self, ctx: FraudContext) -> RuleResult:
        signals = ctx.location
        if not signals.available:
            return self.miss(rule_error=signals.error or "signals_unavailable")
        details = {
            "distinct_countries": signals.distinct_countries,
            "distinct_networks": signals.distinct_networks,
            "max_distinct": self._max_distinct,
        }
        distinct = max(signals.distinct_countries, signals.distinct_networks)
        return self.hit(**details) if distinct > self._max_distinct else self.miss(**details)
