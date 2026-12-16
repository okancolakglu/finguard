"""Money on the wire: always a string with exactly 4 decimal places (see ADR-0002)."""

from decimal import Decimal
from typing import Annotated

from pydantic import PlainSerializer

MONEY_QUANTUM = Decimal("0.0001")


def format_money(value: Decimal) -> str:
    return str(value.quantize(MONEY_QUANTUM))


MoneyOut = Annotated[Decimal, PlainSerializer(format_money, return_type=str)]
