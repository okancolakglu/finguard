import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import pytest
from pydantic import ValidationError

from app.models.enums import TransactionStatus, TransactionType
from app.models.transaction import Transaction
from app.schemas.transfer import TransferRequest, TransferResponse, render_transfer


def _request(**overrides: Any) -> dict[str, Any]:
    return {
        "source_account_id": str(uuid.uuid4()),
        "destination_account_id": str(uuid.uuid4()),
        "amount": "12.5",
        **overrides,
    }


def test_valid_request_parses_amount_as_decimal() -> None:
    request = TransferRequest.model_validate(_request(description="rent"))

    assert request.amount == Decimal("12.5")
    assert request.description == "rent"


@pytest.mark.parametrize(
    "overrides",
    [
        {"amount": 12.5},
        {"amount": "0"},
        {"amount": "-5"},
        {"amount": "1.00001"},
        {"description": "x" * 141},
        {"unexpected": "field"},
    ],
)
def test_invalid_requests_are_rejected(overrides: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        TransferRequest.model_validate(_request(**overrides))


def test_rendered_body_is_the_public_response_with_string_money() -> None:
    transaction = Transaction(
        id=uuid.uuid4(),
        type=TransactionType.TRANSFER,
        status=TransactionStatus.COMPLETED,
        amount=Decimal("12.5"),
        currency="TRY",
        source_account_id=uuid.uuid4(),
        destination_account_id=uuid.uuid4(),
        initiated_by=uuid.uuid4(),
        reference="rent",
        created_at=datetime(2026, 12, 17, 9, 30, tzinfo=UTC),
        completed_at=datetime(2026, 12, 17, 9, 30, tzinfo=UTC),
        fraud_score=12,
    )

    body = render_transfer(transaction)

    assert body["amount"] == "12.5000"
    assert body["description"] == "rent"
    assert "fraud_score" not in body
    assert "initiated_by" not in body
    # A stored body validates back into the same public model.
    assert TransferResponse.model_validate(body).model_dump(mode="json") == body
