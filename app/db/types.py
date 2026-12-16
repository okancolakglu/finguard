"""Shared column types."""

from decimal import Decimal

from sqlalchemy import Numeric

# Every monetary column (ADR-0002). Never Float.
MONEY = Numeric(19, 4)
ZERO = Decimal("0.0000")
