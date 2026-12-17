import uuid
from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import TransactionStatus, TransactionType
from app.schemas.account import AccountResponse
from app.schemas.money import MoneyIn, MoneyOut


class DepositRequest(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={"examples": [{"amount": "1000.00", "reference": "Opening balance"}]}
    )

    amount: MoneyIn
    reference: Annotated[str | None, Field(max_length=140)] = None


class TransactionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    type: TransactionType
    status: TransactionStatus
    amount: MoneyOut
    currency: str
    destination_account_id: uuid.UUID
    initiated_by: uuid.UUID
    reference: str | None
    created_at: datetime
    completed_at: datetime | None


class DepositResponse(BaseModel):
    transaction: TransactionResponse
    account: AccountResponse
