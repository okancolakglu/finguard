"""Metrics endpoint, business metrics and structured log context."""

import json
import logging
import uuid
from collections.abc import AsyncIterator, Iterator

import pytest
from httpx import AsyncClient
from prometheus_client import REGISTRY
from pydantic import SecretStr

from app.api.deps import get_fraud_evaluator
from app.core.config import Settings
from app.core.resources import AppResources
from app.models.enums import Role
from tests.integration.conftest import ScriptedFraudEvaluator, app_client
from tests.integration.helpers import (
    PASSWORD,
    create_customer_account,
    open_funded_account,
    post_transfer,
    signed_in,
)

METRICS_TOKEN = "metrics-token-for-tests-0123456789abcdef"


def sample(name: str, **labels: str) -> float:
    return REGISTRY.get_sample_value(name, labels) or 0.0


# ---------------------------------------------------------------- /metrics protection


@pytest.mark.parametrize(
    ("token", "presented", "expected"),
    [
        (None, METRICS_TOKEN, 404),  # disabled when no token is configured
        (METRICS_TOKEN, None, 401),
        (METRICS_TOKEN, "wrong-token", 401),
        (METRICS_TOKEN, METRICS_TOKEN, 200),
    ],
)
async def test_metrics_endpoint_requires_the_configured_token(
    integration_settings: Settings,
    resources: AppResources,
    token: str | None,
    presented: str | None,
    expected: int,
) -> None:
    del resources
    settings = integration_settings.model_copy(
        update={"metrics_token": SecretStr(token) if token else None}
    )
    headers = {"Authorization": f"Bearer {presented}"} if presented else {}
    async with app_client(settings) as client:
        response = await client.get("/metrics", headers=headers)

    assert response.status_code == expected
    if expected == 200:
        assert response.headers["content-type"].startswith("text/plain")
        assert "finguard_http_requests_total" in response.text


# ---------------------------------------------------------------- business metrics


async def test_money_movement_and_fraud_metrics(
    client: AsyncClient, resources: AppResources, fraud: ScriptedFraudEvaluator
) -> None:
    alice = await signed_in(client, "alice@finguard.io")
    analyst = await signed_in(client, "analyst@finguard.io", Role.ANALYST, resources)
    source = await open_funded_account(client, resources, alice, "100")
    _, destination = await create_customer_account(resources, "TRY")
    before = {
        "completed": sample("finguard_transfers_total", status="COMPLETED"),
        "flagged": sample("finguard_fraud_decisions_total", decision="FLAGGED"),
        "hits": sample("finguard_fraud_rule_hits_total", rule="SCRIPTED"),
        "replays": sample("finguard_idempotent_replays_total"),
        "reviews": sample("finguard_fraud_reviews_total", decision="APPROVE"),
        "lock_waits": sample("finguard_account_lock_wait_seconds_count"),
        "route": sample(
            "finguard_http_requests_total",
            method="GET",
            route="/api/v1/transfers/{transfer_id}",
            status="200",
        ),
    }

    completed = await post_transfer(client, alice, source, destination, "10", key="metrics-key")
    await post_transfer(client, alice, source, destination, "10", key="metrics-key")  # replay
    fraud.score = 50
    flagged = await post_transfer(client, alice, source, destination, "10")
    await client.post(
        f"/api/v1/fraud/transactions/{flagged.json()['id']}/approve",
        json={"note": "verified"},
        headers=analyst.headers,
    )
    await client.get(f"/api/v1/transfers/{completed.json()['id']}", headers=alice.headers)

    assert sample("finguard_transfers_total", status="COMPLETED") == before["completed"] + 1
    assert sample("finguard_fraud_decisions_total", decision="FLAGGED") == before["flagged"] + 1
    assert sample("finguard_fraud_rule_hits_total", rule="SCRIPTED") == before["hits"] + 1
    assert sample("finguard_idempotent_replays_total") == before["replays"] + 1
    assert sample("finguard_fraud_reviews_total", decision="APPROVE") == before["reviews"] + 1
    # Two new transfers and one review took the ordered account lock.
    assert sample("finguard_account_lock_wait_seconds_count") == before["lock_waits"] + 3
    assert (
        sample(
            "finguard_http_requests_total",
            method="GET",
            route="/api/v1/transfers/{transfer_id}",
            status="200",
        )
        == before["route"] + 1
    )


async def test_rejections_and_fail_open_are_counted(
    integration_settings: Settings, resources: AppResources
) -> None:
    del resources
    limited = integration_settings.model_copy(
        update={"rate_limit_login_limit": 1, "login_lockout_threshold": 1}
    )
    without_redis = integration_settings.model_copy(
        update={"redis_port": 1, "redis_socket_timeout_seconds": 0.2}
    )
    before = (
        sample("finguard_rate_limit_rejections_total", policy="login"),
        sample("finguard_login_lockouts_total"),
        sample("finguard_redis_fail_open_total", component="rate_limit"),
    )
    body = {"email": "ghost@finguard.io", "password": "not the password"}

    async with app_client(limited) as client:
        await client.post("/api/v1/auth/login", json=body)  # failure 1: locks the pair
        await client.post("/api/v1/auth/login", json=body)  # over the per-IP login limit
    async with app_client(limited.model_copy(update={"rate_limit_login_limit": 100})) as client:
        await client.post("/api/v1/auth/login", json=body)  # locked out
    async with app_client(without_redis) as client:
        await client.post("/api/v1/auth/login", json=body)

    assert sample("finguard_rate_limit_rejections_total", policy="login") == before[0] + 1
    assert sample("finguard_login_lockouts_total") == before[1] + 1
    # Two policies (AUTH and LOGIN) were bypassed for the one request without Redis.
    assert sample("finguard_redis_fail_open_total", component="rate_limit") == before[2] + 2


# ---------------------------------------------------------------- log context and secrets


class _Collect(logging.Handler):
    def __init__(self, formatter: logging.Formatter | None) -> None:
        super().__init__()
        self.lines: list[str] = []
        self.setFormatter(formatter)

    def emit(self, record: logging.LogRecord) -> None:
        self.lines.append(self.format(record))


@pytest.fixture
async def json_client(
    integration_settings: Settings, resources: AppResources, fraud: ScriptedFraudEvaluator
) -> AsyncIterator[AsyncClient]:
    """JSON logs, as in production."""
    del resources
    settings = integration_settings.model_copy(update={"log_json": True, "log_level": "INFO"})
    async with app_client(settings, {get_fraud_evaluator: lambda: fraud}) as client:
        yield client


@pytest.fixture
def log_lines(json_client: AsyncClient) -> Iterator[list[str]]:
    del json_client  # the app configured logging; reuse its formatter
    root = logging.getLogger()
    handler = _Collect(root.handlers[0].formatter)
    root.addHandler(handler)
    yield handler.lines
    root.removeHandler(handler)


async def test_logs_carry_context_and_never_secrets(
    json_client: AsyncClient,
    resources: AppResources,
    fraud: ScriptedFraudEvaluator,
    log_lines: list[str],
) -> None:
    client = json_client
    alice = await signed_in(client, "alice.smith@finguard.io")
    await client.post(
        "/api/v1/auth/login", json={"email": "alice.smith@finguard.io", "password": "wrong-pass"}
    )
    source = await open_funded_account(client, resources, alice, "100")
    _, destination = await create_customer_account(resources, "TRY")
    fraud.score = 50
    flagged = await post_transfer(client, alice, source, destination, "10")
    await client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": alice.refresh_token},
        headers={"Authorization": f"Bearer {alice.access_token}"},
    )
    await client.get("/api/v1/health/live")

    events = [json.loads(line) for line in log_lines]
    text = "\n".join(log_lines)
    for secret in (PASSWORD, "wrong-pass", alice.access_token, alice.refresh_token):
        assert secret not in text
    assert "alice.smith" not in text  # users are identified by id only

    processed = next(e for e in events if e["event"] == "transfer_processed")
    assert processed["transaction_id"] == flagged.json()["id"]
    assert processed["user_id"] == str(alice.id)
    assert uuid.UUID(processed["request_id"])
    requests = [e for e in events if e["event"] == "http_request"]
    transfer_request = next(e for e in requests if e["path"] == "/api/v1/transfers")
    assert (transfer_request["user_id"], transfer_request["transaction_id"]) == (
        str(alice.id),
        flagged.json()["id"],
    )
    # Context is cleared after every request: the last (anonymous) request has none.
    assert requests[-1]["path"] == "/api/v1/health/live"
    assert "user_id" not in requests[-1]
    assert "transaction_id" not in requests[-1]
