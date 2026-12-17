"""Helpers for translating database errors."""

from typing import Final

from sqlalchemy.exc import DBAPIError, IntegrityError

LOCK_NOT_AVAILABLE: Final = "55P03"  # lock_timeout expired
QUERY_CANCELED: Final = "57014"  # statement_timeout expired


def violated_constraint(error: IntegrityError) -> str | None:
    """Name of the violated constraint, as reported by asyncpg (None if unknown)."""
    driver_error = getattr(error.orig, "__cause__", None)
    name = getattr(driver_error, "constraint_name", None)
    return name if isinstance(name, str) else None


def sqlstate(error: DBAPIError) -> str | None:
    """The PostgreSQL SQLSTATE of a driver error, as reported by asyncpg."""
    driver_error = getattr(error.orig, "__cause__", None)
    code = getattr(driver_error, "sqlstate", None)
    return code if isinstance(code, str) else None
