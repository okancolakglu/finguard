"""Maps exceptions to the uniform ``{"error": {code, message, request_id}}`` envelope."""

from collections.abc import Mapping
from typing import Final

import structlog
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import DBAPIError
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.exceptions import (
    AuthenticationError,
    BusinessRuleViolationError,
    ConflictError,
    DomainError,
    LockTimeoutError,
    NotFoundError,
    PermissionDeniedError,
    ServiceUnavailableError,
    StatementTimeoutError,
    TooManyRequestsError,
)
from app.db.errors import LOCK_NOT_AVAILABLE, QUERY_CANCELED, sqlstate
from app.middleware.request_context import REQUEST_ID_HEADER, get_request_id
from app.schemas.error import ErrorBody, ErrorResponse

logger = structlog.get_logger(__name__)

_STATUS_BY_CATEGORY: Final[dict[type[DomainError], int]] = {
    NotFoundError: 404,
    ConflictError: 409,
    BusinessRuleViolationError: 422,
    AuthenticationError: 401,
    PermissionDeniedError: 403,
    TooManyRequestsError: 429,
    ServiceUnavailableError: 503,
}
_BUSY_BY_SQLSTATE: Final[dict[str, type[ServiceUnavailableError]]] = {
    LOCK_NOT_AVAILABLE: LockTimeoutError,
    QUERY_CANCELED: StatementTimeoutError,
}
_DEFAULT_DOMAIN_STATUS: Final = 400
_CODE_BY_HTTP_STATUS: Final[dict[int, str]] = {
    404: "not_found",
    405: "method_not_allowed",
    413: "payload_too_large",
}


def status_for(error: DomainError) -> int:
    for cls in type(error).__mro__:
        if cls in _STATUS_BY_CATEGORY:
            return _STATUS_BY_CATEGORY[cls]
    return _DEFAULT_DOMAIN_STATUS


def error_response(
    request: Request,
    *,
    status_code: int,
    code: str,
    message: str,
    headers: Mapping[str, str] | None = None,
) -> JSONResponse:
    body = ErrorResponse(
        error=ErrorBody(code=code, message=message, request_id=get_request_id(request))
    )
    return JSONResponse(status_code=status_code, content=body.model_dump(), headers=headers)


def _describe_validation_error(exc: RequestValidationError) -> str:
    errors = exc.errors()
    if not errors:
        return "Request validation failed."
    first = errors[0]
    location = ".".join(str(part) for part in first.get("loc", ()))
    # Never echo the rejected input: it may contain PII or secrets.
    message = f"{location}: {first.get('msg', 'invalid value')}"
    if len(errors) > 1:
        message += f" (and {len(errors) - 1} more error(s))"
    return message


async def _handle_domain_error(request: Request, exc: DomainError) -> JSONResponse:
    headers: dict[str, str] = {}
    if isinstance(exc, AuthenticationError):
        # RFC 6750: a 401 must tell the client which auth scheme to use.
        headers["WWW-Authenticate"] = "Bearer"
    if exc.retry_after_seconds is not None:
        headers["Retry-After"] = str(exc.retry_after_seconds)
    return error_response(
        request,
        status_code=status_for(exc),
        code=exc.code,
        message=exc.message,
        headers=headers or None,
    )


async def _handle_validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
    return error_response(
        request,
        status_code=422,
        code="validation_error",
        message=_describe_validation_error(exc),
    )


async def _handle_http_exception(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    return error_response(
        request,
        status_code=exc.status_code,
        code=_CODE_BY_HTTP_STATUS.get(exc.status_code, "http_error"),
        message=str(exc.detail),
        headers=exc.headers,
    )


async def _handle_database_error(request: Request, exc: DBAPIError) -> JSONResponse:
    """Lock and statement timeouts are transient: 503 + Retry-After. Anything else is a bug.

    The service already rolled back (and released the idempotency key) on its way out.
    """
    busy = _BUSY_BY_SQLSTATE.get(sqlstate(exc) or "")
    if busy is None:
        return await _handle_unexpected_error(request, exc)
    logger.warning("database_busy", code=busy.code)
    retry_after = request.app.state.settings.db_busy_retry_after_seconds
    return await _handle_domain_error(request, busy(retry_after))


async def _handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
    # Runs in Starlette's outermost ServerErrorMiddleware, outside RequestContextMiddleware,
    # so the request ID must be attached explicitly here.
    request_id = get_request_id(request)
    logger.error("unhandled_exception", request_id=request_id, exc_info=exc)
    return error_response(
        request,
        status_code=500,
        code="internal_error",
        message="An unexpected error occurred.",
        headers={REQUEST_ID_HEADER: request_id},
    )


def register_exception_handlers(app: FastAPI) -> None:
    app.exception_handler(DomainError)(_handle_domain_error)
    app.exception_handler(RequestValidationError)(_handle_validation_error)
    app.exception_handler(StarletteHTTPException)(_handle_http_exception)
    app.exception_handler(DBAPIError)(_handle_database_error)
    app.exception_handler(Exception)(_handle_unexpected_error)
