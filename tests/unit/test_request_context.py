import uuid
from collections.abc import AsyncIterator

import pytest
from fastapi import FastAPI, Request
from httpx import ASGITransport, AsyncClient

from app.middleware.request_context import (
    REQUEST_ID_HEADER,
    RequestContextMiddleware,
    get_request_id,
    resolve_request_id,
)


@pytest.fixture
async def client() -> AsyncIterator[AsyncClient]:
    app = FastAPI()
    app.add_middleware(RequestContextMiddleware)

    @app.get("/echo")
    async def echo(request: Request) -> dict[str, str]:
        return {"request_id": get_request_id(request)}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client


def test_generates_uuid_when_header_missing() -> None:
    assert uuid.UUID(resolve_request_id(None))


@pytest.mark.parametrize(
    "incoming", ["short", "x" * 65, "abc def ghi", "id\r\nSet-Cookie:x", "<script>alert</script>"]
)
def test_rejects_unsafe_client_ids(incoming: str) -> None:
    resolved = resolve_request_id(incoming)

    assert resolved != incoming
    assert uuid.UUID(resolved)


async def test_valid_client_id_is_propagated_to_handler_and_response(client: AsyncClient) -> None:
    response = await client.get("/echo", headers={REQUEST_ID_HEADER: "trace-1234_abc.def"})

    assert response.headers[REQUEST_ID_HEADER] == "trace-1234_abc.def"
    assert response.json() == {"request_id": "trace-1234_abc.def"}


async def test_generated_id_matches_between_handler_and_response(client: AsyncClient) -> None:
    response = await client.get("/echo")

    assert response.json()["request_id"] == response.headers[REQUEST_ID_HEADER]
