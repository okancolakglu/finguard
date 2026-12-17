"""The generated OpenAPI document is complete enough for client developers."""

from typing import Any

import pytest

from app.api.openapi import TAGS
from app.core.config import Settings
from app.main import create_app

_METHODS = {"get", "post", "put", "patch", "delete"}
_HEALTH = "/api/v1/health/"


@pytest.fixture
def schema(settings: Settings) -> dict[str, Any]:
    return create_app(settings).openapi()


def _operations(schema: dict[str, Any]) -> list[tuple[str, str, dict[str, Any]]]:
    return [
        (path, method, operation)
        for path, item in schema["paths"].items()
        for method, operation in item.items()
        if method in _METHODS
    ]


def test_every_operation_has_a_summary_and_a_documented_tag(schema: dict[str, Any]) -> None:
    known_tags = {tag["name"] for tag in TAGS}
    for path, method, operation in _operations(schema):
        assert operation.get("summary"), f"{method} {path} has no summary"
        assert set(operation["tags"]) <= known_tags, f"{method} {path}"
    assert {tag["name"] for tag in schema["tags"]} == known_tags


def test_rate_limited_operations_document_429_and_503(schema: dict[str, Any]) -> None:
    for path, method, operation in _operations(schema):
        if path.startswith(_HEALTH):
            continue
        responses = operation["responses"]
        assert {"429", "503"} <= responses.keys(), f"{method} {path}"
        assert "Retry-After" in responses["429"]["headers"]
        assert "Retry-After" in responses["503"]["headers"]


def test_error_examples_use_the_error_envelope(schema: dict[str, Any]) -> None:
    for path, method, operation in _operations(schema):
        for status, response in operation["responses"].items():
            if not status.startswith(("4", "5")) or path.startswith(_HEALTH):
                continue
            example = response["content"]["application/json"]["example"]
            assert set(example["error"]) == {"code", "message", "request_id"}, (method, path)


def test_transfer_route_documents_its_headers(schema: dict[str, Any]) -> None:
    operation = schema["paths"]["/api/v1/transfers"]["post"]
    headers = {p["name"] for p in operation["parameters"] if p["in"] == "header"}
    assert headers == {"Idempotency-Key", "X-Client-Location", "X-Device-Id"}
    assert "Idempotent-Replayed" in operation["responses"]["201"]["headers"]
    assert "Idempotency-Key" in operation["description"]


def test_request_bodies_carry_examples(schema: dict[str, Any]) -> None:
    components = schema["components"]["schemas"]
    for name in ("TransferRequest", "RegisterRequest", "LoginRequest", "DepositRequest"):
        assert components[name].get("examples"), name
