"""The real rule engine end to end: real Postgres, real Redis, an injected clock."""

import time
import uuid
from collections.abc import AsyncIterator
from decimal import Decimal
from typing import Any

import pytest
from httpx import AsyncClient, Response
from sqlalchemy import literal_column, select, text

from app.core.config import Settings
from app.core.resources import AppResources
from app.repositories.fraud import FraudReadRepository
from tests.fakes import FakeClock
from tests.integration.conftest import ScriptedFraudEvaluator, app_client
from tests.integration.helpers import (
    LoggedInUser,
    balances,
    create_customer_account,
    open_funded_account,
    post_transfer,
    scalar,
    signed_in,
)

pytestmark = pytest.mark.usefixtures("healthy_ledger")


@pytest.fixture(autouse=True)
def real_engine(fraud: ScriptedFraudEvaluator) -> None:
    fraud.score = None  # every transfer in this module is scored by the real rules


@pytest.fixture
async def alice(client: AsyncClient) -> LoggedInUser:
    return await signed_in(client, "alice@finguard.io")


@pytest.fixture
async def destination(resources: AppResources) -> uuid.UUID:
    _, account_id = await create_customer_account(resources, "TRY")
    return account_id


async def _evaluation(resources: AppResources, response: Response) -> dict[str, Any]:
    evaluation = await scalar(
        resources,
        "SELECT fraud_evaluation FROM transactions WHERE id = :id",
        id=uuid.UUID(response.json()["id"]),
    )
    assert isinstance(evaluation, dict)
    return evaluation


async def _alert_codes(resources: AppResources, response: Response) -> list[str]:
    async with resources.engine.connect() as connection:
        rows = await connection.execute(
            text("SELECT rule_code FROM fraud_alerts WHERE transaction_id = :id ORDER BY 1"),
            {"id": uuid.UUID(response.json()["id"])},
        )
        return [row[0] for row in rows.all()]


async def _send_history(
    client: AsyncClient,
    sender: LoggedInUser,
    source: uuid.UUID,
    destination: uuid.UUID,
    count: int,
    clock: FakeClock,
) -> None:
    """``count`` completed transfers of 100, then step outside every rule's time window."""
    for _ in range(count):
        response = await post_transfer(client, sender, source, destination, "100")
        assert response.json()["status"] == "COMPLETED", response.text
    clock.advance(minutes=6)


# ---------------------------------------------------------------- single rules


async def test_fourth_country_in_five_minutes_is_flagged_and_held(
    client: AsyncClient, resources: AppResources, alice: LoggedInUser, destination: uuid.UUID
) -> None:
    source = await open_funded_account(client, resources, alice, "1000")
    responses = [
        await post_transfer(
            client, alice, source, destination, "10", headers={"X-Client-Location": country}
        )
        for country in ("TR", "DE", "FR", "IT")
    ]

    assert [r.json()["status"] for r in responses] == ["COMPLETED"] * 3 + ["FLAGGED"]
    flagged = responses[-1]
    assert "fraud_score" not in flagged.json()  # never shown to the initiator
    assert await _alert_codes(resources, flagged) == ["MULTI_LOCATION"]
    account = (await client.get(f"/api/v1/accounts/{source}", headers=alice.headers)).json()
    assert (account["balance"], account["held_amount"], account["available_balance"]) == (
        "970.0000",
        "10.0000",
        "960.0000",
    )


async def test_velocity_window_follows_the_clock(
    client: AsyncClient,
    resources: AppResources,
    alice: LoggedInUser,
    destination: uuid.UUID,
    clock: FakeClock,
) -> None:
    source = await open_funded_account(client, resources, alice, "1000")
    statuses = [
        (await post_transfer(client, alice, source, destination, "1")).json()["status"]
        for _ in range(6)
    ]
    clock.advance(minutes=5, seconds=1)
    after_window = await post_transfer(client, alice, source, destination, "1")

    assert statuses == ["COMPLETED"] * 5 + ["FLAGGED"]
    assert after_window.json()["status"] == "COMPLETED"


async def test_amount_far_above_the_mean_is_flagged(
    client: AsyncClient,
    resources: AppResources,
    alice: LoggedInUser,
    destination: uuid.UUID,
    clock: FakeClock,
) -> None:
    source = await open_funded_account(client, resources, alice, "2000")
    await _send_history(client, alice, source, destination, 5, clock)
    stats = await scalar(
        resources,
        "SELECT concat_ws('|', tx_count, round(mean_amount, 4)) FROM account_stats "
        "WHERE account_id = :id",
        id=source,
    )
    assert stats == "5|100.0000"

    response = await post_transfer(client, alice, source, destination, "600")

    assert response.json()["status"] == "FLAGGED"
    assert await _alert_codes(resources, response) == ["AMOUNT_ANOMALY"]
    assert await balances(resources, source) == [Decimal(1500)]


async def test_amount_rule_ignores_accounts_without_enough_history(
    client: AsyncClient,
    resources: AppResources,
    alice: LoggedInUser,
    destination: uuid.UUID,
    clock: FakeClock,
) -> None:
    source = await open_funded_account(client, resources, alice, "2000")
    await _send_history(client, alice, source, destination, 4, clock)

    response = await post_transfer(client, alice, source, destination, "600")

    assert response.json()["status"] == "COMPLETED"
    amount_rule = next(
        r
        for r in (await _evaluation(resources, response))["rules"]
        if r["code"] == "AMOUNT_ANOMALY"
    )
    assert amount_rule["details"] == {"reason": "insufficient_history", "tx_count": 4}


# ---------------------------------------------------------------- combined rules


async def test_two_rules_together_reject_and_nothing_moves(
    client: AsyncClient,
    resources: AppResources,
    alice: LoggedInUser,
    destination: uuid.UUID,
    clock: FakeClock,
) -> None:
    source = await open_funded_account(client, resources, alice, "10000")
    await _send_history(client, alice, source, destination, 5, clock)
    _, stranger = await create_customer_account(resources, "TRY")

    response = await post_transfer(client, alice, source, stranger, "6000")

    assert response.status_code == 201
    assert response.json()["status"] == "REJECTED"
    assert await _alert_codes(resources, response) == [
        "AMOUNT_ANOMALY",
        "NEW_RECIPIENT_LARGE_AMOUNT",
    ]
    evaluation = await _evaluation(resources, response)
    assert (evaluation["score"], evaluation["decision"]) == (85, "REJECTED")
    assert await balances(resources, source, stranger) == [Decimal(9500), Decimal(0)]
    assert await scalar(
        resources, "SELECT held_amount FROM accounts WHERE id = :id", id=source
    ) == Decimal(0)


# ---------------------------------------------------------------- fail-open


async def test_a_rule_whose_query_fails_does_not_break_the_transfer(
    client: AsyncClient,
    resources: AppResources,
    alice: LoggedInUser,
    destination: uuid.UUID,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A real Postgres error (division by zero) inside the velocity rule's SAVEPOINT."""
    source = await open_funded_account(client, resources, alice, "100")
    monkeypatch.setattr(
        FraudReadRepository,
        "recent_transfers_query",
        staticmethod(lambda *_: select(literal_column("1/0"))),
    )

    response = await post_transfer(client, alice, source, destination, "10")

    assert response.status_code == 201
    assert response.json()["status"] == "COMPLETED"
    velocity = next(
        r for r in (await _evaluation(resources, response))["rules"] if r["code"] == "VELOCITY"
    )
    assert velocity["triggered"] is False
    assert "rule_error" in velocity["details"]
    assert await balances(resources, source, destination) == [Decimal(90), Decimal(10)]


@pytest.fixture
async def client_without_redis(
    integration_settings: Settings, resources: AppResources
) -> AsyncIterator[AsyncClient]:
    """Real engine and clock; Redis address where nothing listens; short timeout."""
    del resources  # cleanup only
    settings = integration_settings.model_copy(
        update={"redis_port": 1, "redis_socket_timeout_seconds": 0.2}
    )
    async with app_client(settings) as client:
        yield client


async def test_without_redis_the_location_rule_is_skipped_and_others_still_work(
    client_without_redis: AsyncClient,
    resources: AppResources,
    integration_settings: Settings,
    destination: uuid.UUID,
) -> None:
    client = client_without_redis
    alice = await signed_in(client, "alice@finguard.io")
    source = await open_funded_account(client, resources, alice, "100")
    timeout = 0.2
    # Per request: five Redis calls (two rate-limit policies, idempotency lock, location
    # signals, response cache), each at most two attempts of one timeout, plus one
    # second of slack for the rest.
    bound = 5 * 2 * timeout + 1

    responses, durations = [], []
    for _ in range(6):
        started = time.perf_counter()
        responses.append(await post_transfer(client, alice, source, destination, "1"))
        durations.append(time.perf_counter() - started)

    assert [r.json()["status"] for r in responses] == ["COMPLETED"] * 5 + ["FLAGGED"]
    assert max(durations) < bound, durations
    rules = {r["code"]: r for r in (await _evaluation(resources, responses[-1]))["rules"]}
    assert rules["MULTI_LOCATION"]["details"] == {"rule_error": "redis_unavailable"}
    assert rules["VELOCITY"]["triggered"] is True
    assert integration_settings.fraud_location_enabled
