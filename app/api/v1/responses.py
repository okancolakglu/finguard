"""OpenAPI documentation for error responses (they all share the error envelope)."""

from typing import Any

from app.schemas.error import ErrorResponse


def error_responses(*status_codes: int) -> dict[int | str, dict[str, Any]]:
    return {code: {"model": ErrorResponse} for code in status_codes}
