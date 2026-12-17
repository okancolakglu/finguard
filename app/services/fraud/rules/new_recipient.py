from decimal import Decimal

from app.core.money import format_money
from app.services.fraud.base import FraudContext, FraudRule, RuleResult


class NewRecipientLargeAmountRule(FraudRule):
    """A large amount to someone this user has never successfully paid before (APP scams).

    The cheap amount check runs first; the database is only asked for large amounts.
    """

    code = "NEW_RECIPIENT_LARGE_AMOUNT"

    def __init__(self, *, threshold: Decimal, weight: int) -> None:
        super().__init__(weight)
        self._threshold = threshold

    async def evaluate(self, ctx: FraudContext) -> RuleResult:
        details = {"threshold": format_money(self._threshold)}
        if ctx.transfer.amount <= self._threshold:
            return self.miss(**details)
        known = await ctx.data.has_completed_transfer(
            ctx.caller_id, ctx.transfer.destination_account_id
        )
        return self.miss(known_recipient=True, **details) if known else self.hit(**details)
