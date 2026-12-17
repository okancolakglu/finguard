"""OpenAPI documentation for error responses (they all share the error envelope)."""

from typing import Any, Final

from app.core.exceptions import (
    AccountNotFoundError,
    DomainError,
    IdempotencyKeyInUseError,
    InsufficientFundsError,
    InvalidTokenError,
    LockTimeoutError,
    PermissionDeniedError,
    RateLimitExceededError,
)
from app.schemas.error import ErrorResponse

_REQUEST_ID: Final = "3f2c9a4e-6b1d-4c8e-9f0a-2d7e5b1c8a90"

# status -> (description, the exception whose code and message serve as the example)
_ERRORS: Final[dict[int, tuple[str, type[DomainError]]]] = {
    401: ("Missing, invalid or expired credentials.", InvalidTokenError),
    403: ("Authenticated, but the role does not allow this operation.", PermissionDeniedError),
    404: (
        "Not found, or not visible to the caller (other users' resources are never "
        "revealed with 403).",
        AccountNotFoundError,
    ),
    409: ("Conflicts with the current state of the resource.", IdempotencyKeyInUseError),
    422: ("Validation error or business rule violation.", InsufficientFundsError),
    429: (
        "Rate limit or login lockout. Retry after the number of seconds in Retry-After.",
        RateLimitExceededError,
    ),
    503: (
        "The database is busy (lock or statement timeout). Safe to retry with the same "
        "Idempotency-Key after Retry-After seconds.",
        LockTimeoutError,
    ),
}

_INT_HEADER: Final = {"schema": {"type": "integer"}}
_HEADERS: Final[dict[int, dict[str, Any]]] = {
    429: {
        "Retry-After": {"description": "Seconds to wait before retrying.", **_INT_HEADER},
        "X-RateLimit-Limit": {"description": "Requests allowed per window.", **_INT_HEADER},
        "X-RateLimit-Remaining": {"description": "Requests left in the window.", **_INT_HEADER},
        "X-RateLimit-Reset": {"description": "Seconds until a slot frees up.", **_INT_HEADER},
    },
    503: {"Retry-After": {"description": "Seconds to wait before retrying.", **_INT_HEADER}},
}


def _example(error: type[DomainError]) -> dict[str, Any]:
    body = {"code": error.code, "message": error.default_message, "request_id": _REQUEST_ID}
    return {"error": body}


def error_responses(*status_codes: int) -> dict[int | str, dict[str, Any]]:
    """Documented error responses, each with a description and an example envelope."""
    responses: dict[int | str, dict[str, Any]] = {}
    for status_code in status_codes:
        description, error = _ERRORS[status_code]
        response: dict[str, Any] = {
            "model": ErrorResponse,
            "description": description,
            "content": {"application/json": {"example": _example(error)}},
        }
        if status_code in _HEADERS:
            response["headers"] = _HEADERS[status_code]
        responses[status_code] = response
    return responses
