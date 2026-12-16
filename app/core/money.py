"""Money helpers shared by every layer (ADR-0002)."""

from decimal import Decimal
from typing import Final

MONEY_QUANTUM: Final = Decimal("0.0001")  # NUMERIC(19,4)


def format_money(value: Decimal) -> str:
    """Canonical text form: exactly four decimal places, never exponent notation."""
    return str(value.quantize(MONEY_QUANTUM))
