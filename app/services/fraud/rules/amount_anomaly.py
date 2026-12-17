from decimal import Decimal

from app.services.fraud.base import FraudContext, FraudRule, RuleResult


class AmountAnomalyRule(FraudRule):
    """An amount far outside the account's own history (Welford mean and variance).

    - ``tx_count >= min_history``: fires above ``multiplier`` x the mean.
    - ``tx_count >= zscore_min_history``: also fires when the z-score exceeds the threshold
      (skipped when the history has no spread: the multiplier check covers that case).
    """

    code = "AMOUNT_ANOMALY"

    def __init__(
        self,
        *,
        multiplier: Decimal,
        min_history: int,
        zscore_min_history: int,
        zscore_threshold: Decimal,
        weight: int,
    ) -> None:
        super().__init__(weight)
        self._multiplier = multiplier
        self._min_history = min_history
        self._zscore_min_history = zscore_min_history
        self._zscore_threshold = zscore_threshold

    async def evaluate(self, ctx: FraudContext) -> RuleResult:
        stats, amount = ctx.stats, ctx.transfer.amount
        if stats.tx_count < self._min_history:
            return self.miss(reason="insufficient_history", tx_count=stats.tx_count)
        ratio = amount / stats.mean if stats.mean > 0 else None
        z_score = self._z_score(amount, ctx)
        details = {
            "tx_count": stats.tx_count,
            "mean": str(stats.mean.quantize(Decimal("0.0001"))),
            "ratio": str(ratio.quantize(Decimal("0.01"))) if ratio is not None else None,
            "z_score": str(z_score.quantize(Decimal("0.01"))) if z_score is not None else None,
        }
        by_ratio = amount > self._multiplier * stats.mean
        by_z_score = z_score is not None and z_score > self._zscore_threshold
        return self.hit(**details) if by_ratio or by_z_score else self.miss(**details)

    def _z_score(self, amount: Decimal, ctx: FraudContext) -> Decimal | None:
        stddev = ctx.stats.stddev
        if ctx.stats.tx_count < self._zscore_min_history or not stddev:
            return None
        return (amount - ctx.stats.mean) / stddev
