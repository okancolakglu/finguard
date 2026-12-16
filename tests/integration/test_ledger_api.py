import uuid
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import text

from app.core.resources import AppResources
from app.models.enums import Role
from tests.integration.helpers import LoggedInUser, deposit, signed_in

VERIFY = "/api/v1/admin/ledger/verify"


def _ledger_url(account_id: uuid.UUID | str) -> str:
    return f"/api/v1/accounts/{account_id}/ledger"


@pytest.fixture
async def admin(client: AsyncClient, resources: AppResources) -> LoggedInUser:
    return await signed_in(client, "admin@finguard.io", Role.ADMIN, resources)


async def _owned_account(client: AsyncClient, email: str) -> tuple[LoggedInUser, str]:
    owner = await signed_in(client, email)
    response = await client.post(
        "/api/v1/accounts", json={"currency": "TRY"}, headers=owner.headers
    )
    return owner, str(response.json()["id"])


async def _all_pages(
    client: AsyncClient, user: LoggedInUser, account_id: str, limit: int
) -> list[list[dict[str, Any]]]:
    pages: list[list[dict[str, Any]]] = []
    cursor: str | None = None
    while True:
        params: dict[str, str | int] = {"limit": limit}
        if cursor:
            params["cursor"] = cursor
        response = await client.get(_ledger_url(account_id), params=params, headers=user.headers)
        assert response.status_code == 200, response.text
        body = response.json()
        pages.append(body["items"])
        cursor = body["next_cursor"]
        if cursor is None:
            return pages


# ---------------------------------------------------------------- ledger history


@pytest.mark.usefixtures("healthy_ledger")
async def test_ledger_is_newest_first_with_string_money(
    client: AsyncClient, admin: LoggedInUser
) -> None:
    owner, account_id = await _owned_account(client, "olga@finguard.io")
    await deposit(client, admin, account_id, "10")
    await deposit(client, admin, account_id, "2.5")

    response = await client.get(_ledger_url(account_id), headers=owner.headers)

    items = response.json()["items"]
    assert [(i["entry_seq"], i["direction"], i["amount"], i["balance_after"]) for i in items] == [
        (2, "CREDIT", "2.5000", "12.5000"),
        (1, "CREDIT", "10.0000", "10.0000"),
    ]
    assert response.json()["next_cursor"] is None


@pytest.mark.usefixtures("healthy_ledger")
async def test_keyset_pages_have_no_gaps_or_duplicates_even_with_concurrent_inserts(
    client: AsyncClient, admin: LoggedInUser
) -> None:
    owner, account_id = await _owned_account(client, "pete@finguard.io")
    for n in range(1, 26):
        await deposit(client, admin, account_id, str(n))

    first = await client.get(_ledger_url(account_id), params={"limit": 10}, headers=owner.headers)
    # New entries arrive between page requests (they must not shift later pages).
    for _ in range(3):
        await deposit(client, admin, account_id, "100")
    rest = []
    cursor = first.json()["next_cursor"]
    while cursor:
        page = await client.get(
            _ledger_url(account_id), params={"limit": 10, "cursor": cursor}, headers=owner.headers
        )
        rest.extend(page.json()["items"])
        cursor = page.json()["next_cursor"]

    seqs = [item["entry_seq"] for item in first.json()["items"] + rest]
    assert seqs == list(range(25, 0, -1))  # exactly the 25 original entries, in order


@pytest.mark.usefixtures("healthy_ledger")
async def test_pagination_covers_every_entry_exactly_once(
    client: AsyncClient, admin: LoggedInUser
) -> None:
    owner, account_id = await _owned_account(client, "quin@finguard.io")
    for _ in range(7):
        await deposit(client, admin, account_id, "1")

    pages = await _all_pages(client, owner, account_id, limit=3)

    assert [len(page) for page in pages] == [3, 3, 1]
    ids = [item["id"] for page in pages for item in page]
    assert len(ids) == len(set(ids)) == 7


async def test_ledger_is_hidden_from_other_users_and_treasury_is_never_exposed(
    client: AsyncClient, resources: AppResources, admin: LoggedInUser
) -> None:
    owner, account_id = await _owned_account(client, "rosa@finguard.io")
    stranger = await signed_in(client, "sven@finguard.io")
    analyst = await signed_in(client, "tara@finguard.io", Role.ANALYST, resources)
    await deposit(client, admin, account_id, "5")
    async with resources.engine.connect() as connection:
        treasury_id = await connection.scalar(text("SELECT id FROM accounts WHERE is_system"))

    assert (await client.get(_ledger_url(account_id), headers=owner.headers)).status_code == 200
    assert (await client.get(_ledger_url(account_id), headers=analyst.headers)).status_code == 200
    assert (await client.get(_ledger_url(account_id), headers=stranger.headers)).status_code == 404
    for actor in (admin, analyst):
        assert (
            await client.get(_ledger_url(treasury_id), headers=actor.headers)
        ).status_code == 404
        response = await client.get(f"/api/v1/accounts/{treasury_id}", headers=actor.headers)
        assert response.status_code == 404


@pytest.mark.parametrize("cursor", ["garbage", "eyJ2IjoxLCJzZXEiOjB9"])
async def test_invalid_cursor_is_a_422(client: AsyncClient, cursor: str) -> None:
    owner, account_id = await _owned_account(client, "uwe@finguard.io")

    response = await client.get(
        _ledger_url(account_id), params={"cursor": cursor}, headers=owner.headers
    )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_cursor"


# ---------------------------------------------------------------- verify endpoint


@pytest.mark.usefixtures("healthy_ledger")
async def test_verify_is_healthy_after_deposits(client: AsyncClient, admin: LoggedInUser) -> None:
    _, account_id = await _owned_account(client, "vera@finguard.io")
    await deposit(client, admin, account_id, "42.4242")

    response = await client.get(VERIFY, headers=admin.headers)

    assert response.status_code == 200
    assert response.json() == {"healthy": True, "discrepancies": []}


async def test_verify_reports_a_corrupted_balance(
    client: AsyncClient, resources: AppResources, admin: LoggedInUser
) -> None:
    _, account_id = await _owned_account(client, "will@finguard.io")
    await deposit(client, admin, account_id, "100")
    async with resources.engine.begin() as connection:
        await connection.execute(
            text("UPDATE accounts SET balance = 1000 WHERE id = :id"), {"id": account_id}
        )

    full = (await client.get(VERIFY, headers=admin.headers)).json()
    scoped = (
        await client.get(VERIFY, params={"account_id": account_id}, headers=admin.headers)
    ).json()

    assert full["healthy"] is False
    assert {
        "kind": "BALANCE_MISMATCH",
        "subject_id": account_id,
        "expected": "100.0000",
        "actual": "1000.0000",
    } in full["discrepancies"]
    assert {
        "kind": "GLOBAL_SUM_NONZERO",
        "subject_id": None,
        "expected": "0.0000",
        "actual": "900.0000",
    } in full["discrepancies"]
    assert [d["kind"] for d in scoped["discrepancies"]] == ["BALANCE_MISMATCH"]


@pytest.mark.parametrize("role", [Role.USER, Role.ANALYST])
async def test_verify_is_admin_only(
    client: AsyncClient, resources: AppResources, role: Role
) -> None:
    actor = await signed_in(client, f"{role.lower()}-v@finguard.io", role, resources)

    response = await client.get(VERIFY, headers=actor.headers)

    assert response.status_code == 403
