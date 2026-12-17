import uuid
from datetime import datetime
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import TransactionStatus
from app.models.transaction import Transaction
from app.schemas.money import MoneyIn, MoneyOut


class TransferRequest(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={
            "examples": [
                {
                    "source_account_id": "0b6f1d1e-3c55-4a8e-9b51-7d0c2f4e8a11",
                    "destination_account_id": "8d2e4f60-91a7-4c3b-b2d5-1e6f7a8b9c02",
                    "amount": "125.50",
                    "description": "Invoice 2026-041",
                }
            ]
        },
    )

    source_account_id: uuid.UUID
    destination_account_id: uuid.UUID
    amount: MoneyIn
    description: Annotated[str | None, Field(max_length=140)] = None


class TransferResponse(BaseModel):
    """Public view of a transfer. Fraud score, IP and device are deliberately omitted."""

    # The ORM column is ``reference`` (shared with deposits); the API calls it description.
    model_config = ConfigDict(from_attributes=True, validate_by_name=True)

    id: uuid.UUID
    status: TransactionStatus
    amount: MoneyOut
    currency: str
    source_account_id: uuid.UUID
    destination_account_id: uuid.UUID
    description: str | None = Field(validation_alias="reference")
    created_at: datetime
    completed_at: datetime | None


class TransferPageResponse(BaseModel):
    items: list[TransferResponse]
    next_cursor: str | None


def render_transfer(transaction: Transaction) -> dict[str, Any]:
    """JSON body of a transfer, as stored for idempotent replay."""
    return TransferResponse.model_validate(transaction).model_dump(mode="json")
