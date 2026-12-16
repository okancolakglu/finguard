import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.core.resources import AppResources
from app.models.enums import Role
from tests.integration.helpers import LoggedInUser, signed_in

ACCOUNTS = "/api/v1/accounts"


async def _open(client: AsyncClient, user: LoggedInUser, currency: str = "TRY") -> dict[str, str]:
    response = await client.post(ACCOUNTS, json={"currency": currency}, headers=user.headers)
    assert response.status_code == 201, response.text
    account: dict[str, str] = response.json()
    return account


async def test_open_account_starts_empty_with_string_money(client: AsyncClient) -> None:
    user = await signed_in(client, "sam@finguard.io")

    account = await _open(client, user, "EUR")

    assert account["owner_id"] == str(user.id)
    assert account["currency"] == "EUR"
    assert account["status"] == "ACTIVE"
    assert account["balance"] == "0.0000"
    assert account["held_amount"] == "0.0000"
    assert account["available_balance"] == "0.0000"


async def test_one_account_per_currency(client: AsyncClient) -> None:
    user = await signed_in(client, "tina@finguard.io")
    await _open(client, user, "USD")

    response = await client.post(ACCOUNTS, json={"currency": "USD"}, headers=user.headers)

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "account_already_exists"


async def test_unsupported_currency_is_rejected(client: AsyncClient) -> None:
    user = await signed_in(client, "uma@finguard.io")

    response = await client.post(ACCOUNTS, json={"currency": "XYZ"}, headers=user.headers)

    assert response.status_code == 422


async def test_list_returns_only_own_accounts(client: AsyncClient) -> None:
    owner = await signed_in(client, "victor@finguard.io")
    other = await signed_in(client, "wendy@finguard.io")
    await _open(client, owner, "TRY")
    await _open(client, owner, "USD")
    await _open(client, other, "TRY")

    response = await client.get(ACCOUNTS, headers=owner.headers)

    assert response.status_code == 200
    assert [a["currency"] for a in response.json()] == ["TRY", "USD"]
    assert {a["owner_id"] for a in response.json()} == {str(owner.id)}


async def test_foreign_account_is_hidden_from_users_but_visible_to_staff(
    client: AsyncClient, resources: AppResources
) -> None:
    owner = await signed_in(client, "xena@finguard.io")
    stranger = await signed_in(client, "yuri@finguard.io")
    analyst = await signed_in(client, "zoe@finguard.io", Role.ANALYST, resources)
    account = await _open(client, owner)
    url = f"{ACCOUNTS}/{account['id']}"

    as_owner = await client.get(url, headers=owner.headers)
    as_stranger = await client.get(url, headers=stranger.headers)
    as_analyst = await client.get(url, headers=analyst.headers)
    unknown = await client.get(f"{ACCOUNTS}/{uuid.uuid4()}", headers=stranger.headers)

    assert as_owner.status_code == 200
    assert as_analyst.status_code == 200
    # Indistinguishable from a non-existent account: no existence leak.
    assert as_stranger.status_code == unknown.status_code == 404
    assert as_stranger.json()["error"]["code"] == "account_not_found"


async def test_only_admin_can_freeze_an_account(
    client: AsyncClient, resources: AppResources
) -> None:
    owner = await signed_in(client, "adam@finguard.io")
    analyst = await signed_in(client, "beth@finguard.io", Role.ANALYST, resources)
    admin = await signed_in(client, "carl@finguard.io", Role.ADMIN, resources)
    account = await _open(client, owner)
    url = f"{ACCOUNTS}/{account['id']}/status"

    by_owner = await client.patch(url, json={"status": "FROZEN"}, headers=owner.headers)
    by_analyst = await client.patch(url, json={"status": "FROZEN"}, headers=analyst.headers)
    by_admin = await client.patch(url, json={"status": "FROZEN"}, headers=admin.headers)

    assert by_owner.status_code == by_analyst.status_code == 403
    assert by_admin.status_code == 200
    assert by_admin.json()["status"] == "FROZEN"


async def test_accounts_require_authentication(client: AsyncClient) -> None:
    response = await client.get(ACCOUNTS)

    assert response.status_code == 401


@pytest.mark.parametrize(
    "assignment",
    ["balance = -1", "held_amount = -1", "held_amount = balance + 1", "currency = 'try'"],
)
async def test_database_enforces_account_invariants(
    client: AsyncClient, resources: AppResources, assignment: str
) -> None:
    """Defence in depth: even buggy code or a manual UPDATE cannot break the invariants."""
    user = await signed_in(client, f"inv-{uuid.uuid4().hex[:8]}@finguard.io")
    account = await _open(client, user)

    with pytest.raises(IntegrityError):
        async with resources.engine.begin() as connection:
            await connection.execute(
                text(f"UPDATE accounts SET {assignment} WHERE id = :id"),  # noqa: S608 - test constants
                {"id": account["id"]},
            )
