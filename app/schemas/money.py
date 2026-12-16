"""Money on the wire (ADR-0002).

Output: always a string with exactly 4 decimal places.
Input: only a JSON string such as "125.50": positive, at most 4 decimals, at most 15
integer digits (fits NUMERIC(19,4)). JSON numbers are rejected because clients that
send them have usually already passed the value through a binary float.
"""

import re
from decimal import Decimal
from typing import Annotated, Final

from pydantic import BeforeValidator, PlainSerializer, WithJsonSchema

MONEY_QUANTUM = Decimal("0.0001")
_MONEY_PATTERN: Final = r"^\d{1,15}(\.\d{1,4})?$"
_MONEY_RE: Final = re.compile(_MONEY_PATTERN)


def format_money(value: Decimal) -> str:
    return str(value.quantize(MONEY_QUANTUM))


def parse_money(value: object) -> Decimal:
    if not isinstance(value, str):
        msg = 'amount must be a JSON string, e.g. "125.50"'
        raise ValueError(msg)  # pydantic turns ValueError (not TypeError) into a 422
    if not _MONEY_RE.fullmatch(value):
        msg = "amount must be a plain decimal with at most 15 integer digits and 4 decimals"
        raise ValueError(msg)
    amount = Decimal(value)
    if amount <= 0:
        msg = "amount must be greater than zero"
        raise ValueError(msg)
    return amount


MoneyOut = Annotated[Decimal, PlainSerializer(format_money, return_type=str)]
MoneyIn = Annotated[
    Decimal,
    BeforeValidator(parse_money),
    WithJsonSchema({"type": "string", "pattern": _MONEY_PATTERN, "examples": ["125.50"]}),
]
