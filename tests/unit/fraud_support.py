"""Builders for fraud unit tests: a context with sensible defaults and a fake read port."""

import uuid
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from app.models.enums import Role
from app.services.fraud.base import DraftTransfer, FraudContext, LocationSignals, StatsSnapshot

NOW = datetime(2026, 12, 17, 12, 0, tzinfo=UTC)
SOURCE = uuid.UUID(int=1)
DESTINATION = uuid.UUID(int=2)
CALLER = uuid.UUID(int=3)


@dataclass
class FakeReads:
    """FraudReadPort double; records the arguments of every call."""

    recent_transfers: int = 0
    paid_before: bool = False
    calls: list[tuple[str, Any]] = field(default_factory=list)

    async def count_transfers_since(self, source_account_id: uuid.UUID, since: datetime) -> int:
        self.calls.append(("count_transfers_since", (source_account_id, since)))
        return self.recent_transfers

    async def has_completed_transfer(
        self, initiated_by: uuid.UUID, destination_account_id: uuid.UUID
    ) -> bool:
        self.calls.append(("has_completed_transfer", (initiated_by, destination_account_id)))
        return self.paid_before


def make_ctx(
    amount: str = "100",
    *,
    reads: FakeReads | None = None,
    stats: StatsSnapshot | None = None,
    location: LocationSignals | None = None,
) -> FraudContext:
    return FraudContext(
        transfer=DraftTransfer(SOURCE, DESTINATION, Decimal(amount), "TRY"),
        caller_id=CALLER,
        caller_role=Role.USER,
        ip_address=None,
        location_country=None,
        device_id=None,
        now=NOW,
        stats=stats or StatsSnapshot(),
        location=location or LocationSignals(available=True),
        data=reads or FakeReads(),
    )


def with_amount(ctx: FraudContext, amount: str) -> FraudContext:
    return replace(ctx, transfer=replace(ctx.transfer, amount=Decimal(amount)))
