"""The fraud screening contract (ADR-0015).

A rule sees one ``FraudContext`` and returns one ``RuleResult``. The context carries data
that was already collected (location signals from Redis, gathered *before* the account
locks: ADR-0017) and a narrow read port for cheap indexed queries inside the current DB
transaction. It deliberately exposes no network client: rules run while account rows
are locked and must not wait on anything outside the database.
"""

import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from ipaddress import IPv4Address, IPv6Address
from typing import Any, ClassVar, Final, Protocol

from app.core.config import Settings
from app.models.enums import FraudOutcome, Role

MAX_SCORE: Final = 100


@dataclass(frozen=True, slots=True)
class StatsSnapshot:
    """Outgoing completed amounts of the source account *before* this transfer (Welford)."""

    tx_count: int = 0
    mean: Decimal = Decimal(0)
    m2: Decimal = Decimal(0)

    @property
    def variance(self) -> Decimal | None:
        """Sample variance (n - 1), as ``statistics.variance``; None below two samples."""
        return self.m2 / (self.tx_count - 1) if self.tx_count >= 2 else None  # noqa: PLR2004

    @property
    def stddev(self) -> Decimal | None:
        variance = self.variance
        return variance.sqrt() if variance is not None else None


@dataclass(frozen=True, slots=True)
class LocationSignals:
    """Distinct locations of the user within the window, this attempt included."""

    available: bool
    distinct_countries: int = 0
    distinct_networks: int = 0
    error: str | None = None

    @classmethod
    def unavailable(cls, error: str) -> "LocationSignals":
        return cls(available=False, error=error)


@dataclass(frozen=True, slots=True)
class DraftTransfer:
    """The transfer being decided; not persisted yet."""

    source_account_id: uuid.UUID
    destination_account_id: uuid.UUID
    amount: Decimal
    currency: str


class FraudReadPort(Protocol):
    """Cheap, indexed reads in the current transaction (each in its own SAVEPOINT)."""

    async def count_transfers_since(self, source_account_id: uuid.UUID, since: datetime) -> int:
        """Transfers (any status) from the account created at or after ``since``."""
        ...

    async def has_completed_transfer(
        self, initiated_by: uuid.UUID, destination_account_id: uuid.UUID
    ) -> bool: ...


@dataclass(frozen=True, slots=True)
class FraudContext:
    transfer: DraftTransfer
    caller_id: uuid.UUID
    caller_role: Role
    ip_address: IPv4Address | IPv6Address | None
    location_country: str | None
    device_id: str | None
    now: datetime  # injected clock: windows are deterministic in tests
    stats: StatsSnapshot
    location: LocationSignals
    data: FraudReadPort


@dataclass(frozen=True, slots=True)
class RuleResult:
    code: str
    triggered: bool
    score: int
    details: dict[str, Any] = field(default_factory=dict)

    def as_json(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "triggered": self.triggered,
            "score": self.score,
            "details": self.details,
        }


class FraudRule(ABC):
    """One independent, configurable check. Subclasses set ``code`` and ``evaluate``."""

    code: ClassVar[str]

    def __init__(self, weight: int) -> None:
        self.weight = weight

    @abstractmethod
    async def evaluate(self, ctx: FraudContext) -> RuleResult: ...

    def hit(self, **details: Any) -> RuleResult:
        return RuleResult(self.code, triggered=True, score=self.weight, details=details)

    def miss(self, **details: Any) -> RuleResult:
        return RuleResult(self.code, triggered=False, score=0, details=details)


@dataclass(frozen=True, slots=True)
class FraudDecision:
    score: int
    decision: FraudOutcome
    results: tuple[RuleResult, ...] = ()

    @property
    def triggered(self) -> tuple[RuleResult, ...]:
        return tuple(result for result in self.results if result.triggered)

    def as_json(self) -> dict[str, Any]:
        return {
            "score": self.score,
            "decision": self.decision,
            "rules": [result.as_json() for result in self.results],
        }


class FraudEvaluator(Protocol):
    async def evaluate(self, ctx: FraudContext) -> FraudDecision: ...


def decide(score: int, settings: Settings) -> FraudOutcome:
    if score >= settings.fraud_reject_threshold:
        return FraudOutcome.REJECTED
    if score >= settings.fraud_flag_threshold:
        return FraudOutcome.FLAGGED
    return FraudOutcome.APPROVED
