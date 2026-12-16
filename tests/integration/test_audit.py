import pytest
from httpx import AsyncClient
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.core.resources import AppResources
from app.models.enums import Role
from tests.integration.helpers import LoggedInUser, create_customer_account, deposit, signed_in

pytestmark = pytest.mark.usefixtures("healthy_ledger")


@pytest.fixture
async def admin(client: AsyncClient, resources: AppResources) -> LoggedInUser:
    return await signed_in(client, "admin@finguard.io", Role.ADMIN, resources)


async def _audit_rows(resources: AppResources) -> list[tuple[object, ...]]:
    async with resources.engine.connect() as connection:
        rows = await connection.execute(
            text(
                "SELECT actor_id, action, entity, entity_id, meta "
                "FROM audit_logs ORDER BY created_at"
            )
        )
        return [tuple(row) for row in rows.all()]


async def test_deposit_writes_an_audit_row(
    client: AsyncClient, resources: AppResources, admin: LoggedInUser
) -> None:
    _, account_id = await create_customer_account(resources, "EUR")

    body = await deposit(client, admin, account_id, "12.5")

    assert await _audit_rows(resources) == [
        (
            admin.id,
            "account.deposit",
            "account",
            account_id,
            {"transaction_id": body["transaction"]["id"], "amount": "12.5000", "currency": "EUR"},
        )
    ]


async def test_freeze_and_unfreeze_write_audit_rows(
    client: AsyncClient, resources: AppResources, admin: LoggedInUser
) -> None:
    _, account_id = await create_customer_account(resources)
    url = f"/api/v1/admin/accounts/{account_id}/status"

    await client.patch(url, json={"status": "FROZEN"}, headers=admin.headers)
    await client.patch(url, json={"status": "ACTIVE"}, headers=admin.headers)

    rows = await _audit_rows(resources)
    assert [(action, meta) for _, action, _, _, meta in rows] == [
        ("account.status_changed", {"from": "ACTIVE", "to": "FROZEN"}),
        ("account.status_changed", {"from": "FROZEN", "to": "ACTIVE"}),
    ]


async def test_failed_operations_leave_no_audit_trace(
    client: AsyncClient, resources: AppResources, admin: LoggedInUser
) -> None:
    _, account_id = await create_customer_account(resources)
    await client.patch(
        f"/api/v1/admin/accounts/{account_id}/status",
        json={"status": "CLOSED"},
        headers=admin.headers,
    )

    rejected = await client.post(
        f"/api/v1/admin/accounts/{account_id}/deposit", json={"amount": "1"}, headers=admin.headers
    )

    assert rejected.status_code == 422
    assert [action for _, action, *_ in await _audit_rows(resources)] == ["account.status_changed"]


@pytest.mark.parametrize(
    "statement",
    ["UPDATE audit_logs SET action = 'tampered'", "DELETE FROM audit_logs"],
    ids=["update", "delete"],
)
async def test_audit_log_is_append_only(
    client: AsyncClient, resources: AppResources, admin: LoggedInUser, statement: str
) -> None:
    _, account_id = await create_customer_account(resources)
    await deposit(client, admin, account_id, "1")

    with pytest.raises(DBAPIError, match="append-only"):
        async with resources.engine.begin() as connection:
            await connection.execute(text(statement))
