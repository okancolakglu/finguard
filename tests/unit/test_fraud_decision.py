import uuid
from decimal import Decimal

import pytest

from app.core.config import Settings
from app.services.fraud.base import FraudAssessment, FraudContext, FraudDecision, decide
from app.services.fraud.stub import ApproveAllEvaluator


@pytest.mark.parametrize(
    ("score", "decision"),
    [
        (0, FraudDecision.APPROVED),
        (39, FraudDecision.APPROVED),
        (40, FraudDecision.FLAGGED),
        (79, FraudDecision.FLAGGED),
        (80, FraudDecision.REJECTED),
        (100, FraudDecision.REJECTED),
    ],
)
def test_thresholds_from_settings_decide_the_outcome(
    settings: Settings, score: int, decision: FraudDecision
) -> None:
    assert decide(score, settings) is decision


@pytest.mark.parametrize("score", [-1, 101])
def test_score_must_be_within_range(score: int) -> None:
    with pytest.raises(ValueError, match="fraud score"):
        FraudAssessment(score=score)


async def test_stub_approves_everything() -> None:
    context = FraudContext(
        initiated_by=uuid.uuid4(),
        source_account_id=uuid.uuid4(),
        destination_account_id=uuid.uuid4(),
        amount=Decimal("1000000"),
        currency="TRY",
        location_country=None,
        ip_address=None,
        device_id=None,
    )

    assessment = await ApproveAllEvaluator().evaluate(context)

    assert assessment.score == 0
