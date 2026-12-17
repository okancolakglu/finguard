"""Analyst review workflow over the API: approve, reject, triage, reporting, permissions."""

import uuid
from decimal import Decimal
from typing import Any

import pytest
from httpx import AsyncClient, Response
from sqlalchemy import text

from app.core.resources import AppResources
from app.models.enums import Role
from tests.integration.conftest import ScriptedFraudEvaluator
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


@pytest.fixture
async def alice(client: AsyncClient) -> LoggedInUser:
    return await signed_in(client, "alice@finguard.io")


@pytest.fixture
async def analyst(client: AsyncClient, resources: AppResources) -> LoggedInUser:
    return await signed_in(client, "analyst@finguard.io", Role.ANALYST, resources)


@pytest.fixture
async def accounts(
    client: AsyncClient, resources: AppResources, alice: LoggedInUser
) -> tuple[uuid.UUID, uuid.UUID]:
    source = await open_funded_account(client, resources, alice, "500")
    _, destination = await create_customer_account(resources, "TRY")
    return source, destination


async def _transfer(
    client: AsyncClient,
    sender: LoggedInUser,
    accounts: tuple[uuid.UUID, uuid.UUID],
    fraud: ScriptedFraudEvaluator,
    score: int,
    amount: str = "200",
) -> dict[str, Any]:
    fraud.score = score
    response = await post_transfer(client, sender, *accounts, amount)
    fraud.score = 0
    assert response.status_code == 201, response.text
    body: dict[str, Any] = response.json()
    return body


def _review(client: AsyncClient, reviewer: LoggedInUser, transaction_id: str, action: str) -> Any:
    return client.post(
        f"/api/v1/fraud/transactions/{transaction_id}/{action}",
        json={"note": f"{action} after calling the customer"},
        headers=reviewer.headers,
    )


async def _audit_count(resources: AppResources, entity_id: str) -> int:
    return int(
        await scalar(
            resources,
            "SELECT count(*) FROM audit_logs WHERE entity_id = :id",
            id=uuid.UUID(entity_id),
        )
    )


def _code(response: Response) -> str:
    return str(response.json()["error"]["code"])


# ---------------------------------------------------------------- approve / reject


async def test_approve_moves_the_held_money_and_closes_the_alerts(
    client: AsyncClient,
    resources: AppResources,
    alice: LoggedInUser,
    analyst: LoggedInUser,
    accounts: tuple[uuid.UUID, uuid.UUID],
    fraud: ScriptedFraudEvaluator,
) -> None:
    source, destination = accounts
    flagged = await _transfer(client, alice, accounts, fraud, score=55)

    response = await _review(client, analyst, flagged["id"], "approve")

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["already_reviewed"] is False
    assert body["transaction"]["status"] == "COMPLETED"
    assert body["transaction"]["fraud_score"] == 55  # staff view shows the score
    assert body["transaction"]["fraud_decision"] == "FLAGGED"
    [alert] = body["alerts"]
    assert (alert["review_status"], alert["reviewed_by"]) == ("DISMISSED", str(analyst.id))
    assert alert["review_note"] == "approve after calling the customer"
    assert await balances(resources, source, destination) == [Decimal(300), Decimal(200)]
    assert (
        await scalar(resources, "SELECT held_amount FROM accounts WHERE id = :id", id=source) == 0
    )
    assert (
        await scalar(
            resources, "SELECT tx_count FROM account_stats WHERE account_id = :id", id=source
        )
        == 1
    )
    action = await scalar(
        resources,
        "SELECT action FROM audit_logs WHERE entity_id = :id",
        id=uuid.UUID(flagged["id"]),
    )
    assert action == "transfer.review_approved"


async def test_reject_releases_the_hold_and_confirms_the_alerts(
    client: AsyncClient,
    resources: AppResources,
    alice: LoggedInUser,
    analyst: LoggedInUser,
    accounts: tuple[uuid.UUID, uuid.UUID],
    fraud: ScriptedFraudEvaluator,
) -> None:
    source, destination = accounts
    flagged = await _transfer(client, alice, accounts, fraud, score=55)

    response = await _review(client, analyst, flagged["id"], "reject")

    assert response.status_code == 200
    assert response.json()["transaction"]["status"] == "REJECTED"
    assert response.json()["transaction"]["failure_reason"] == "REVIEW_REJECTED"
    assert response.json()["alerts"][0]["review_status"] == "CONFIRMED"
    assert await balances(resources, source, destination) == [Decimal(500), Decimal(0)]
    assert (
        await scalar(resources, "SELECT held_amount FROM accounts WHERE id = :id", id=source) == 0
    )
    seen_by_alice = await client.get(f"/api/v1/transfers/{flagged['id']}", headers=alice.headers)
    assert seen_by_alice.json()["status"] == "REJECTED"
    assert "fraud_score" not in seen_by_alice.json()


async def test_repeating_a_decision_returns_the_current_state_without_side_effects(
    client: AsyncClient,
    resources: AppResources,
    alice: LoggedInUser,
    analyst: LoggedInUser,
    accounts: tuple[uuid.UUID, uuid.UUID],
    fraud: ScriptedFraudEvaluator,
) -> None:
    flagged = await _transfer(client, alice, accounts, fraud, score=55)
    await _review(client, analyst, flagged["id"], "approve")

    again = await _review(client, analyst, flagged["id"], "approve")
    opposite = await _review(client, analyst, flagged["id"], "reject")

    assert again.status_code == 200
    assert again.json()["already_reviewed"] is True
    assert again.json()["transaction"]["status"] == "COMPLETED"
    assert opposite.status_code == 409
    assert _code(opposite) == "transaction_already_reviewed"
    assert "COMPLETED" in opposite.json()["error"]["message"]
    assert await _audit_count(resources, flagged["id"]) == 1
    assert await balances(resources, accounts[0]) == [Decimal(300)]


async def test_blocked_settlement_changes_nothing_but_reject_still_works(
    client: AsyncClient,
    resources: AppResources,
    alice: LoggedInUser,
    analyst: LoggedInUser,
    accounts: tuple[uuid.UUID, uuid.UUID],
    fraud: ScriptedFraudEvaluator,
) -> None:
    source, destination = accounts
    flagged = await _transfer(client, alice, accounts, fraud, score=55)
    async with resources.engine.begin() as connection:
        await connection.execute(
            text("UPDATE accounts SET status = 'FROZEN' WHERE id = :id"), {"id": destination}
        )

    approve = await _review(client, analyst, flagged["id"], "approve")

    assert approve.status_code == 409
    assert _code(approve) == "settlement_blocked"
    current = await client.get(f"/api/v1/transfers/{flagged['id']}", headers=analyst.headers)
    assert current.json()["status"] == "FLAGGED"
    assert await scalar(
        resources, "SELECT held_amount FROM accounts WHERE id = :id", id=source
    ) == Decimal(200)
    assert await _audit_count(resources, flagged["id"]) == 0

    reject = await _review(client, analyst, flagged["id"], "reject")
    assert reject.status_code == 200
    assert await balances(resources, source) == [Decimal(500)]


# ---------------------------------------------------------------- who may review what


async def test_users_cannot_use_any_fraud_endpoint(
    client: AsyncClient,
    alice: LoggedInUser,
    accounts: tuple[uuid.UUID, uuid.UUID],
    fraud: ScriptedFraudEvaluator,
) -> None:
    flagged = await _transfer(client, alice, accounts, fraud, score=55)
    bob = await signed_in(client, "bob@finguard.io")

    responses = [
        await client.get("/api/v1/fraud/alerts", headers=bob.headers),
        await client.get(f"/api/v1/fraud/alerts/{uuid.uuid4()}", headers=bob.headers),
        await client.get("/api/v1/fraud/stats", headers=bob.headers),
        await _review(client, bob, flagged["id"], "approve"),
        await _review(client, bob, flagged["id"], "reject"),
    ]

    assert [r.status_code for r in responses] == [403] * 5


async def test_four_eyes_the_initiator_cannot_review_their_own_transfer(
    client: AsyncClient,
    resources: AppResources,
    analyst: LoggedInUser,
    fraud: ScriptedFraudEvaluator,
) -> None:
    own_source = await open_funded_account(client, resources, analyst, "500")
    _, destination = await create_customer_account(resources, "TRY")
    flagged = await _transfer(client, analyst, (own_source, destination), fraud, score=55)

    response = await _review(client, analyst, flagged["id"], "approve")

    assert response.status_code == 403
    assert _code(response) == "four_eyes_violation"
    assert await balances(resources, own_source) == [Decimal(500)]


async def test_only_flagged_transfers_are_reviewable(
    client: AsyncClient,
    resources: AppResources,
    alice: LoggedInUser,
    analyst: LoggedInUser,
    accounts: tuple[uuid.UUID, uuid.UUID],
    fraud: ScriptedFraudEvaluator,
) -> None:
    completed = await _transfer(client, alice, accounts, fraud, score=0, amount="1")
    rejected = await _transfer(client, alice, accounts, fraud, score=90, amount="1")
    deposit_id = await scalar(resources, "SELECT id FROM transactions WHERE type = 'DEPOSIT'")

    for transfer in (completed, rejected):
        response = await _review(client, analyst, transfer["id"], "approve")
        assert (response.status_code, _code(response)) == (409, "transaction_not_reviewable")
    for missing in (str(deposit_id), str(uuid.uuid4())):
        assert (await _review(client, analyst, missing, "reject")).status_code == 404


async def test_a_review_needs_a_note(
    client: AsyncClient,
    alice: LoggedInUser,
    analyst: LoggedInUser,
    accounts: tuple[uuid.UUID, uuid.UUID],
    fraud: ScriptedFraudEvaluator,
) -> None:
    flagged = await _transfer(client, alice, accounts, fraud, score=55)

    for body in ({}, {"note": ""}, {"note": "x" * 501}):
        response = await client.post(
            f"/api/v1/fraud/transactions/{flagged['id']}/approve",
            json=body,
            headers=analyst.headers,
        )
        assert response.status_code == 422


# ---------------------------------------------------------------- triage and reporting


async def test_alerts_are_listed_filtered_and_explained(
    client: AsyncClient,
    alice: LoggedInUser,
    analyst: LoggedInUser,
    accounts: tuple[uuid.UUID, uuid.UUID],
    fraud: ScriptedFraudEvaluator,
) -> None:
    first = await _transfer(client, alice, accounts, fraud, score=55, amount="10")
    second = await _transfer(client, alice, accounts, fraud, score=95, amount="10")
    third = await _transfer(client, alice, accounts, fraud, score=60, amount="10")
    await _review(client, analyst, first["id"], "reject")

    seen: list[str] = []
    cursor: str | None = None
    while True:
        params = {"limit": "2"} | ({"cursor": cursor} if cursor else {})
        page = await client.get("/api/v1/fraud/alerts", params=params, headers=analyst.headers)
        seen += [alert["transaction_id"] for alert in page.json()["items"]]
        cursor = page.json()["next_cursor"]
        if cursor is None:
            break
    open_alerts = await client.get(
        "/api/v1/fraud/alerts", params={"review_status": "OPEN"}, headers=analyst.headers
    )
    by_rule = await client.get(
        "/api/v1/fraud/alerts", params={"rule_code": "VELOCITY"}, headers=analyst.headers
    )

    assert seen == [third["id"], second["id"], first["id"]]
    assert [a["transaction_id"] for a in open_alerts.json()["items"]] == [third["id"], second["id"]]
    assert by_rule.json()["items"] == []

    alert_id = open_alerts.json()["items"][0]["id"]
    detail = (await client.get(f"/api/v1/fraud/alerts/{alert_id}", headers=analyst.headers)).json()
    assert detail["transaction"]["id"] == third["id"]
    assert detail["transaction"]["fraud_score"] == 60
    assert detail["transaction"]["ip_address"] == "127.0.0.1"
    assert [rule["code"] for rule in detail["rule_results"]] == ["SCRIPTED"]
    assert [a["id"] for a in detail["related_alerts"]] == [alert_id]
    missing = await client.get(f"/api/v1/fraud/alerts/{uuid.uuid4()}", headers=analyst.headers)
    assert (missing.status_code, _code(missing)) == (404, "fraud_alert_not_found")


async def test_stats_count_decisions_rules_and_reviews(
    client: AsyncClient,
    alice: LoggedInUser,
    analyst: LoggedInUser,
    accounts: tuple[uuid.UUID, uuid.UUID],
    fraud: ScriptedFraudEvaluator,
) -> None:
    await _transfer(client, alice, accounts, fraud, score=0, amount="1")
    await _transfer(client, alice, accounts, fraud, score=0, amount="1")
    flagged = await _transfer(client, alice, accounts, fraud, score=50, amount="1")
    await _transfer(client, alice, accounts, fraud, score=90, amount="1")
    await _review(client, analyst, flagged["id"], "approve")

    stats = (await client.get("/api/v1/fraud/stats", headers=analyst.headers)).json()

    assert stats["by_decision"] == {"APPROVED": 2, "FLAGGED": 1, "REJECTED": 1}
    assert stats["by_rule"] == {"SCRIPTED": 2}
    assert stats["by_review_status"] == {"DISMISSED": 1, "OPEN": 1}
    empty = await client.get(
        "/api/v1/fraud/stats",
        params={"from": "2020-01-01T00:00:00Z", "to": "2020-01-02T00:00:00Z"},
        headers=analyst.headers,
    )
    assert empty.json()["by_decision"] == {}
