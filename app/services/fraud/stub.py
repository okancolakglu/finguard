"""Placeholder evaluator used until the rule engine is wired in."""

from app.services.fraud.base import FraudAssessment, FraudContext


class ApproveAllEvaluator:
    """Scores every transfer 0, so every valid transfer is APPROVED."""

    async def evaluate(self, context: FraudContext) -> FraudAssessment:
        del context
        return FraudAssessment(score=0)
