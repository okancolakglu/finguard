from datetime import timedelta

from app.services.fraud.base import FraudContext, FraudRule, RuleResult


class VelocityRule(FraudRule):
    """Too many transfers from one account in a short window (card-testing, account takeover).

    Fires when this transfer would be number ``max_transfers + 1`` (or later) within the
    window. Counts every recorded attempt, whatever its outcome.
    """

    code = "VELOCITY"

    def __init__(self, *, max_transfers: int, window: timedelta, weight: int) -> None:
        super().__init__(weight)
        self._max_transfers = max_transfers
        self._window = window

    async def evaluate(self, ctx: FraudContext) -> RuleResult:
        recent = await ctx.data.count_transfers_since(
            ctx.transfer.source_account_id, ctx.now - self._window
        )
        details = {
            "recent_transfers": recent,
            "max_transfers": self._max_transfers,
            "window_seconds": int(self._window.total_seconds()),
        }
        return self.hit(**details) if recent >= self._max_transfers else self.miss(**details)
