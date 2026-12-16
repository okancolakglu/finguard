import uuid
from datetime import UTC, datetime
from decimal import Decimal

import pytest
from pydantic import ValidationError

from app.models.account import Account
from app.models.enums import AccountStatus, Currency
from app.schemas.account import AccountCreateRequest, AccountResponse
from app.schemas.money import format_money


def test_account_create_rejects_unsupported_currency() -> None:
    with pytest.raises(ValidationError, match="currency"):
        AccountCreateRequest.model_validate({"currency": "BTC"})


@pytest.mark.parametrize(
    ("value", "expected"),
    [(Decimal(0), "0.0000"), (Decimal("12.5"), "12.5000"), (Decimal("1E+3"), "1000.0000")],
)
def test_money_is_formatted_with_four_decimals(value: Decimal, expected: str) -> None:
    assert format_money(value) == expected


def test_account_response_serializes_money_as_strings() -> None:
    account = Account(
        id=uuid.uuid4(),
        owner_id=uuid.uuid4(),
        currency=Currency.TRY,
        balance=Decimal("150.5"),
        held_amount=Decimal("50"),
        status=AccountStatus.ACTIVE,
        created_at=datetime.now(UTC),
    )

    payload = AccountResponse.model_validate(account).model_dump(mode="json")

    assert payload["balance"] == "150.5000"
    assert payload["held_amount"] == "50.0000"
    assert payload["available_balance"] == "100.5000"
