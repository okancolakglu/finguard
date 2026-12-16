import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.models.enums import AccountStatus, Currency
from app.schemas.money import MoneyOut


class AccountCreateRequest(BaseModel):
    currency: Currency


class AccountStatusUpdateRequest(BaseModel):
    status: AccountStatus


class AccountResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    owner_id: uuid.UUID
    currency: Currency
    status: AccountStatus
    balance: MoneyOut
    held_amount: MoneyOut
    available_balance: MoneyOut
    created_at: datetime
