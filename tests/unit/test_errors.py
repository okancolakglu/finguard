from collections.abc import AsyncIterator
from typing import Annotated

import pytest
from fastapi import FastAPI, Query
from httpx import ASGITransport, AsyncClient

from app.api.errors import register_exception_handlers, status_for
from app.core.exceptions import (
    AuthenticationError,
    BusinessRuleViolationError,
    ConflictError,
    DomainError,
    InvalidTokenError,
    NotFoundError,
    PermissionDeniedError,
)
from app.middleware.request_context import REQUEST_ID_HEADER, RequestContextMiddleware


class InsufficientFundsError(BusinessRuleViolationError):
    code = "insufficient_funds"


def _build_app() -> FastAPI:
    app = FastAPI()
    register_exception_handlers(app)
    app.add_middleware(RequestContextMiddleware)

    @app.get("/domain")
    async def raise_domain_error() -> None:
        raise InsufficientFundsError("Available balance is too low.")

    @app.get("/unauthenticated")
    async def raise_auth_error() -> None:
        raise InvalidTokenError

    @app.get("/boom")
    async def raise_unexpected() -> None:
        msg = "db password=secret leaked"
        raise RuntimeError(msg)

    @app.get("/validate")
    async def validate(amount: Annotated[int, Query(gt=0)]) -> dict[str, int]:
        return {"amount": amount}

    return app


@pytest.fixture
async def client() -> AsyncIterator[AsyncClient]:
    transport = ASGITransport(app=_build_app(), raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client


@pytest.mark.parametrize(
    ("error", "expected_status"),
    [
        (NotFoundError(), 404),
        (ConflictError(), 409),
        (BusinessRuleViolationError(), 422),
        (InsufficientFundsError(), 422),
        (AuthenticationError(), 401),
        (PermissionDeniedError(), 403),
        (DomainError(), 400),
    ],
)
def test_status_for_maps_categories_including_subclasses(
    error: DomainError, expected_status: int
) -> None:
    assert status_for(error) == expected_status


async def test_domain_error_uses_envelope_with_specific_code(client: AsyncClient) -> None:
    response = await client.get("/domain")

    assert response.status_code == 422
    assert response.json() == {
        "error": {
            "code": "insufficient_funds",
            "message": "Available balance is too low.",
            "request_id": response.headers[REQUEST_ID_HEADER],
        }
    }


async def test_authentication_errors_carry_www_authenticate_header(client: AsyncClient) -> None:
    response = await client.get("/unauthenticated")

    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == "Bearer"
    assert response.json()["error"]["code"] == "invalid_token"


async def test_unexpected_error_returns_generic_500_without_details(client: AsyncClient) -> None:
    response = await client.get("/boom")

    assert response.status_code == 500
    error = response.json()["error"]
    assert error["code"] == "internal_error"
    assert "secret" not in response.text
    assert error["request_id"] == response.headers[REQUEST_ID_HEADER]


async def test_validation_error_names_field_without_echoing_input(client: AsyncClient) -> None:
    response = await client.get("/validate", params={"amount": "-987654"})

    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "validation_error"
    assert error["message"].startswith("query.amount:")
    assert "-987654" not in error["message"]


async def test_unknown_route_uses_envelope(client: AsyncClient) -> None:
    response = await client.get("/does-not-exist")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


async def test_wrong_method_uses_envelope(client: AsyncClient) -> None:
    response = await client.post("/domain")

    assert response.status_code == 405
    assert response.json()["error"]["code"] == "method_not_allowed"
