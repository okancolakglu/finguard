"""The fraud evaluation contract used by the transfer service.

An evaluator only scores (0-100); turning a score into a decision uses the configured
thresholds, so policy changes need no code change. Until the rule engine is wired
in, a stub that approves everything is injected.
"""

import uuid
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum
from ipaddress import IPv4Address, IPv6Address
from typing import Protocol

from app.core.config import Settings

MAX_SCORE = 100


class FraudDecision(StrEnum):
    APPROVED = "APPROVED"  # money moves now
    FLAGGED = "FLAGGED"  # funds are held until an analyst approves or rejects
    REJECTED = "REJECTED"  # nothing moves


@dataclass(frozen=True, slots=True)
class FraudContext:
    """Everything known about a transfer attempt, after validation and with locks held."""

    initiated_by: uuid.UUID
    source_account_id: uuid.UUID
    destination_account_id: uuid.UUID
    amount: Decimal
    currency: str
    location_country: str | None
    ip_address: IPv4Address | IPv6Address | None
    device_id: str | None


@dataclass(frozen=True, slots=True)
class FraudAssessment:
    score: int
    reasons: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not 0 <= self.score <= MAX_SCORE:
            msg = f"fraud score must be within 0..{MAX_SCORE}, got {self.score}"
            raise ValueError(msg)


class FraudEvaluator(Protocol):
    async def evaluate(self, context: FraudContext) -> FraudAssessment: ...


def decide(score: int, settings: Settings) -> FraudDecision:
    if score >= settings.fraud_reject_threshold:
        return FraudDecision.REJECTED
    if score >= settings.fraud_flag_threshold:
        return FraudDecision.FLAGGED
    return FraudDecision.APPROVED
