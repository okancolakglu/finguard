"""Transfers: happy path, validation, fraud outcomes, idempotent replay, read endpoints."""

import uuid
from decimal import Decimal

import pytest
from httpx import AsyncClient

from app.core.resources import AppResources
from app.models.enums import Role
from tests.integration.conftest import ScriptedFraudEvaluator
from tests.integration.helpers import (
    LoggedInUser,
    balances,
    create_customer_account,
    credit_from_treasury,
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
async def source(client: AsyncClient, resources: AppResources, alice: LoggedInUser) -> uuid.UUID:
    return await open_funded_account(client, resources, alice, "500")


@pytest.fixture
async def destination(resources: AppResources) -> uuid.UUID:
    _, account_id = await create_customer_account(resources, "TRY")
    return account_id


def _error_code(response_json: dict[str, dict[str, str]]) -> str:
    return response_json["error"]["code"]


# ---------------------------------------------------------------- happy path


async def test_completed_transfer_moves_money_and_writes_two_entries(
    client: AsyncClient,
    resources: AppResources,
    alice: LoggedInUser,
    source: uuid.UUID,
    destination: uuid.UUID,
) -> None:
    response = await client.post(
        "/api/v1/transfers",
        json={
            "source_account_id": str(source),
            "destination_account_id": str(destination),
            "amount": "120.5",
            "description": "rent",
        },
        headers={
            **alice.headers,
            "Idempotency-Key": "rent-2026-12",
            "X-Client-Location": "TR",
            "X-Device-Id": "iphone-15",
        },
    )

    assert response.status_code == 201, response.text
    assert "Idempotent-Replayed" not in response.headers
    body = response.json()
    assert body | {"id": None, "created_at": None, "completed_at": None} == {
        "id": None,
        "status": "COMPLETED",
        "amount": "120.5000",
        "currency": "TRY",
        "source_account_id": str(source),
        "destination_account_id": str(destination),
        "description": "rent",
        "created_at": None,
        "completed_at": None,
    }
    assert await balances(resources, source, destination) == [Decimal("379.5"), Decimal("120.5")]
    entries = await scalar(
        resources,
        "SELECT count(*) FROM ledger_entries WHERE transaction_id = :id",
        id=uuid.UUID(body["id"]),
    )
    assert entries == 2
    context = await scalar(
        resources,
        "SELECT concat_ws('|', location_country, host(ip_address), device_id, fraud_score) "
        "FROM transactions WHERE id = :id",
        id=uuid.UUID(body["id"]),
    )
    assert context == "TR|127.0.0.1|iphone-15|0"


async def test_fraud_evaluator_receives_the_validated_context(
    client: AsyncClient,
    alice: LoggedInUser,
    source: uuid.UUID,
    destination: uuid.UUID,
    fraud: ScriptedFraudEvaluator,
) -> None:
    await post_transfer(client, alice, source, destination, "10", headers={"X-Device-Id": "d-1"})

    [context] = fraud.seen
    assert (context.caller_id, context.transfer.source_account_id) == (alice.id, source)
    assert (context.transfer.amount, context.transfer.currency) == (Decimal(10), "TRY")
    assert context.device_id == "d-1"
    assert context.location.available  # collected from Redis before the locks


# ---------------------------------------------------------------- fraud outcomes


async def test_flagged_transfer_holds_funds_without_moving_them(
    client: AsyncClient,
    resources: AppResources,
    alice: LoggedInUser,
    source: uuid.UUID,
    destination: uuid.UUID,
    fraud: ScriptedFraudEvaluator,
) -> None:
    fraud.score = 50

    response = await post_transfer(client, alice, source, destination, "200")

    assert response.status_code == 201
    assert response.json()["status"] == "FLAGGED"
    assert response.json()["completed_at"] is None
    account = (await client.get(f"/api/v1/accounts/{source}", headers=alice.headers)).json()
    assert (account["balance"], account["held_amount"], account["available_balance"]) == (
        "500.0000",
        "200.0000",
        "300.0000",
    )
    assert await balances(resources, destination) == [Decimal(0)]
    assert await scalar(resources, "SELECT count(*) FROM ledger_entries WHERE account_id = :id",
                        id=destination) == 0  # fmt: skip


async def test_held_funds_are_not_available_for_another_transfer(
    client: AsyncClient,
    alice: LoggedInUser,
    source: uuid.UUID,
    destination: uuid.UUID,
    fraud: ScriptedFraudEvaluator,
) -> None:
    fraud.score = 79
    assert (await post_transfer(client, alice, source, destination, "400")).status_code == 201
    fraud.score = 0

    response = await post_transfer(client, alice, source, destination, "100.0001")

    assert response.status_code == 422
    assert _error_code(response.json()) == "insufficient_funds"


async def test_rejected_transfer_is_recorded_but_nothing_moves(
    client: AsyncClient,
    resources: AppResources,
    alice: LoggedInUser,
    source: uuid.UUID,
    destination: uuid.UUID,
    fraud: ScriptedFraudEvaluator,
) -> None:
    fraud.score = 80

    response = await post_transfer(client, alice, source, destination, "50")

    assert response.status_code == 201
    assert response.json()["status"] == "REJECTED"
    assert await balances(resources, source, destination) == [Decimal(500), Decimal(0)]
    reason = await scalar(
        resources,
        "SELECT failure_reason FROM transactions WHERE id = :id",
        id=uuid.UUID(response.json()["id"]),
    )
    assert reason == "FRAUD_REJECTED"


# ---------------------------------------------------------------- validation


@pytest.mark.parametrize(
    ("amount", "code"),
    [
        ("500.0001", "insufficient_funds"),
        ("100000.0001", "amount_exceeds_limit"),
    ],
)
async def test_business_rule_violations_are_422_and_leave_no_trace(
    client: AsyncClient,
    resources: AppResources,
    alice: LoggedInUser,
    source: uuid.UUID,
    destination: uuid.UUID,
    amount: str,
    code: str,
) -> None:
    response = await post_transfer(client, alice, source, destination, amount)

    assert response.status_code == 422
    assert _error_code(response.json()) == code
    assert await scalar(resources, "SELECT count(*) FROM transactions WHERE type = 'TRANSFER'") == 0


@pytest.mark.parametrize("amount", ["0", "-5", "1.00001", 10.5, "abc"])
async def test_malformed_amounts_are_rejected(
    client: AsyncClient,
    alice: LoggedInUser,
    source: uuid.UUID,
    destination: uuid.UUID,
    amount: object,
) -> None:
    response = await client.post(
        "/api/v1/transfers",
        json={
            "source_account_id": str(source),
            "destination_account_id": str(destination),
            "amount": amount,
        },
        headers={**alice.headers, "Idempotency-Key": "malformed-amount"},
    )

    assert response.status_code == 422
    assert _error_code(response.json()) == "validation_error"


async def test_same_account_transfer_is_rejected(
    client: AsyncClient, alice: LoggedInUser, source: uuid.UUID
) -> None:
    response = await post_transfer(client, alice, source, source, "1")

    assert response.status_code == 422
    assert _error_code(response.json()) == "same_account_transfer"


async def test_currency_mismatch_is_rejected(
    client: AsyncClient, resources: AppResources, alice: LoggedInUser, source: uuid.UUID
) -> None:
    _, euro_account = await create_customer_account(resources, "EUR")

    response = await post_transfer(client, alice, source, euro_account, "1")

    assert response.status_code == 422
    assert _error_code(response.json()) == "currency_mismatch"


@pytest.mark.parametrize("frozen", ["source", "destination"])
async def test_frozen_accounts_cannot_send_or_receive(
    client: AsyncClient,
    resources: AppResources,
    alice: LoggedInUser,
    source: uuid.UUID,
    destination: uuid.UUID,
    frozen: str,
) -> None:
    admin = await signed_in(client, "admin@finguard.io", Role.ADMIN, resources)
    target = source if frozen == "source" else destination
    freeze = await client.patch(
        f"/api/v1/admin/accounts/{target}/status", json={"status": "FROZEN"}, headers=admin.headers
    )
    assert freeze.status_code == 200

    response = await post_transfer(client, alice, source, destination, "1")

    assert response.status_code == 422
    assert _error_code(response.json()) == "account_not_active"


async def test_someone_elses_source_account_is_not_found(
    client: AsyncClient,
    resources: AppResources,
    source: uuid.UUID,
    destination: uuid.UUID,
) -> None:
    mallory = await signed_in(client, "mallory@finguard.io")

    response = await post_transfer(client, mallory, source, destination, "1")

    assert response.status_code == 404
    assert _error_code(response.json()) == "account_not_found"
    assert await balances(resources, source) == [Decimal(500)]


@pytest.mark.parametrize("target", ["unknown", "treasury"])
async def test_unknown_or_system_destination_is_not_found(
    client: AsyncClient,
    resources: AppResources,
    alice: LoggedInUser,
    source: uuid.UUID,
    target: str,
) -> None:
    treasury = await scalar(resources, "SELECT id FROM accounts WHERE is_system")
    destination = uuid.uuid4() if target == "unknown" else treasury

    response = await post_transfer(client, alice, source, destination, "1")

    assert response.status_code == 404


@pytest.mark.parametrize(
    "headers",
    [
        {},  # missing key
        {"Idempotency-Key": "short"},
        {"Idempotency-Key": "has spaces in it"},
        {"Idempotency-Key": "k" * 256},
        {"Idempotency-Key": "valid-key-1", "X-Client-Location": "TUR"},
        {"Idempotency-Key": "valid-key-1", "X-Device-Id": "x" * 129},
    ],
)
async def test_invalid_headers_are_rejected(
    client: AsyncClient,
    alice: LoggedInUser,
    source: uuid.UUID,
    destination: uuid.UUID,
    headers: dict[str, str],
) -> None:
    response = await client.post(
        "/api/v1/transfers",
        json={
            "source_account_id": str(source),
            "destination_account_id": str(destination),
            "amount": "1",
        },
        headers={**alice.headers, **headers},
    )

    assert response.status_code == 422
    assert _error_code(response.json()) == "validation_error"


async def test_transfers_require_authentication(client: AsyncClient) -> None:
    response = await client.post("/api/v1/transfers", json={})

    assert response.status_code == 401


# ---------------------------------------------------------------- idempotency, sequential


async def test_retry_replays_the_original_response(
    client: AsyncClient,
    resources: AppResources,
    alice: LoggedInUser,
    source: uuid.UUID,
    destination: uuid.UUID,
) -> None:
    first = await post_transfer(client, alice, source, destination, "10", key="retry-key-1")
    retry = await post_transfer(client, alice, source, destination, "10.0000", key="retry-key-1")

    assert retry.status_code == first.status_code == 201
    assert retry.headers["Idempotent-Replayed"] == "true"
    assert retry.content == first.content
    assert await balances(resources, source) == [Decimal(490)]


async def test_reusing_a_key_with_a_different_payload_is_rejected(
    client: AsyncClient,
    resources: AppResources,
    alice: LoggedInUser,
    source: uuid.UUID,
    destination: uuid.UUID,
) -> None:
    await post_transfer(client, alice, source, destination, "10", key="reused-key-1")

    response = await post_transfer(client, alice, source, destination, "11", key="reused-key-1")

    assert response.status_code == 422
    assert _error_code(response.json()) == "idempotency_key_reused"
    assert await balances(resources, source) == [Decimal(490)]


async def test_keys_are_scoped_per_user(
    client: AsyncClient,
    resources: AppResources,
    alice: LoggedInUser,
    source: uuid.UUID,
    destination: uuid.UUID,
) -> None:
    bob = await signed_in(client, "bob@finguard.io")
    bob_source = await open_funded_account(client, resources, bob, "100")

    first = await post_transfer(client, alice, source, destination, "10", key="shared-key-1")
    second = await post_transfer(client, bob, bob_source, destination, "10", key="shared-key-1")

    assert (first.status_code, second.status_code) == (201, 201)
    assert "Idempotent-Replayed" not in second.headers


async def test_a_failed_attempt_does_not_burn_the_key(
    client: AsyncClient,
    resources: AppResources,
    alice: LoggedInUser,
    source: uuid.UUID,
    destination: uuid.UUID,
) -> None:
    too_much = await post_transfer(client, alice, source, destination, "600", key="top-up-key")
    assert too_much.status_code == 422

    await credit_from_treasury(resources, source, "100")
    retried = await post_transfer(client, alice, source, destination, "600", key="top-up-key")

    assert retried.status_code == 201
    assert "Idempotent-Replayed" not in retried.headers


# ---------------------------------------------------------------- read endpoints


async def test_initiator_and_staff_can_read_a_transfer_others_cannot(
    client: AsyncClient,
    resources: AppResources,
    alice: LoggedInUser,
    source: uuid.UUID,
    destination: uuid.UUID,
) -> None:
    created = (await post_transfer(client, alice, source, destination, "10")).json()
    analyst = await signed_in(client, "analyst@finguard.io", Role.ANALYST, resources)
    mallory = await signed_in(client, "mallory@finguard.io")
    url = f"/api/v1/transfers/{created['id']}"

    assert (await client.get(url, headers=alice.headers)).json() == created
    assert (await client.get(url, headers=analyst.headers)).status_code == 200
    assert (await client.get(url, headers=mallory.headers)).status_code == 404
    unknown = await client.get(f"/api/v1/transfers/{uuid.uuid4()}", headers=alice.headers)
    assert unknown.status_code == 404


async def test_deposits_are_not_visible_as_transfers(
    client: AsyncClient, resources: AppResources, alice: LoggedInUser, source: uuid.UUID
) -> None:
    deposit_id = await scalar(
        resources, "SELECT id FROM transactions WHERE destination_account_id = :id", id=source
    )
    analyst = await signed_in(client, "analyst@finguard.io", Role.ANALYST, resources)

    response = await client.get(f"/api/v1/transfers/{deposit_id}", headers=analyst.headers)

    assert response.status_code == 404
    assert (await client.get("/api/v1/transfers", headers=alice.headers)).json()["items"] == []


async def test_listing_is_newest_first_paginated_and_filterable(
    client: AsyncClient,
    alice: LoggedInUser,
    source: uuid.UUID,
    destination: uuid.UUID,
    fraud: ScriptedFraudEvaluator,
) -> None:
    created = []
    for index in range(5):
        fraud.score = 50 if index == 2 else 0
        response = await post_transfer(client, alice, source, destination, f"{index + 1}")
        created.append(response.json()["id"])

    seen: list[str] = []
    cursor: str | None = None
    while True:
        params = {"limit": "2"} | ({"cursor": cursor} if cursor else {})
        page = (await client.get("/api/v1/transfers", params=params, headers=alice.headers)).json()
        seen += [item["id"] for item in page["items"]]
        # A transfer made between pages appears on top, never inside the remaining pages.
        if cursor is None:
            fraud.score = 0
            await post_transfer(client, alice, source, destination, "0.5")
        cursor = page["next_cursor"]
        if cursor is None:
            break

    assert seen == list(reversed(created))
    flagged = await client.get(
        "/api/v1/transfers", params={"status": "FLAGGED"}, headers=alice.headers
    )
    assert [item["id"] for item in flagged.json()["items"]] == [created[2]]
    bad_cursor = await client.get(
        "/api/v1/transfers", params={"cursor": "garbage"}, headers=alice.headers
    )
    assert bad_cursor.status_code == 422
