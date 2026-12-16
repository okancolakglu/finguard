import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.models.enums import LedgerDirection
from app.schemas.money import MoneyOut
from app.services.ledger_integrity import DiscrepancyKind


class LedgerEntryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    transaction_id: uuid.UUID
    entry_seq: int
    direction: LedgerDirection
    amount: MoneyOut
    balance_after: MoneyOut
    created_at: datetime


class LedgerPageResponse(BaseModel):
    items: list[LedgerEntryResponse]
    next_cursor: str | None  # None: this is the last page


class DiscrepancyResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    kind: DiscrepancyKind
    subject_id: uuid.UUID | None
    expected: MoneyOut
    actual: MoneyOut


class LedgerVerificationResponse(BaseModel):
    healthy: bool
    discrepancies: list[DiscrepancyResponse]
