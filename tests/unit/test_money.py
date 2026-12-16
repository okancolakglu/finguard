from decimal import Decimal

import pytest
from pydantic import BaseModel, ValidationError

from app.schemas.money import MoneyIn, format_money, parse_money


class _Payload(BaseModel):
    amount: MoneyIn


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("10", Decimal(10)),
        ("0.0001", Decimal("0.0001")),
        ("125.50", Decimal("125.50")),
        ("999999999999999.9999", Decimal("999999999999999.9999")),
    ],
)
def test_accepts_positive_decimal_strings(raw: str, expected: Decimal) -> None:
    assert parse_money(raw) == expected
    assert _Payload.model_validate_json(f'{{"amount": "{raw}"}}').amount == expected


@pytest.mark.parametrize(
    "raw",
    [
        "10.5",  # JSON number (float)
        "10",  # JSON number (int)
        '"0"',
        '"0.0000"',
        '"-1"',
        '"1.00001"',  # more than 4 decimals
        '"1e3"',
        '"1,000.00"',
        '" 1"',
        '"abc"',
        '"NaN"',
        '"Infinity"',
        '"1000000000000000"',  # 16 integer digits: does not fit NUMERIC(19,4)
        "null",
    ],
)
def test_rejects_everything_else(raw: str) -> None:
    with pytest.raises(ValidationError, match="amount"):
        _Payload.model_validate_json(f'{{"amount": {raw}}}')


def test_json_schema_advertises_a_string() -> None:
    schema = _Payload.model_json_schema()["properties"]["amount"]

    assert schema["type"] == "string"


@pytest.mark.parametrize(
    ("value", "expected"),
    [(Decimal(0), "0.0000"), (Decimal("12.5"), "12.5000"), (Decimal("1E+3"), "1000.0000")],
)
def test_output_always_has_four_decimals(value: Decimal, expected: str) -> None:
    assert format_money(value) == expected
