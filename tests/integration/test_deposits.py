import asyncio
import random
import uuid
from decimal import Decimal

import pytest
from httpx import AsyncClient
from sqlalchemy import text

from app.core.resources import AppResources
from app.models.enums import Role
from tests.integration.helpers import LoggedInUser, create_customer_account, deposit, signed_in

pytestmark = pytest.mark.usefixtures("healthy_ledger")


def _url(account_id: uuid.UUID | str) -> str:
    return f"/api/v1/admin/accounts/{account_id}/deposit"


@pytest.fixture
async def admin(client: AsyncClient, resources: AppResources) -> LoggedInUser:
    return await signed_in(client, "admin@finguard.io", Role.ADMIN, resources)


async def _rows(resources: AppResources, sql: str, **params: object) -> list[tuple[object, ...]]:
    async with resources.engine.connect() as connection:
        return [tuple(row) for row in (await connection.execute(text(sql), params)).all()]


async def _balance(resources: AppResources, account_id: uuid.UUID) -> Decimal:
    [(balance,)] = await _rows(
        resources, "SELECT balance FROM accounts WHERE id = :id", id=account_id
    )
    assert isinstance(balance, Decimal)
    return balance


# ---------------------------------------------------------------- happy path


async def test_deposit_moves_money_consistently(
    client: AsyncClient, resources: AppResources, admin: LoggedInUser
) -> None:
    _, account_id = await create_customer_account(resources, "TRY")

    response = await client.post(
        _url(account_id),
        json={"amount": "250.75", "reference": "Wire #42"},
        headers=admin.headers,
    )

    assert response.status_code == 201
    body = response.json()
    assert body["account"]["balance"] == "250.7500"
    assert body["transaction"] | {"id": None, "created_at": None, "completed_at": None} == {
        "id": None,
        "type": "DEPOSIT",
        "status": "COMPLETED",
        "amount": "250.7500",
        "currency": "TRY",
        "destination_account_id": str(account_id),
        "initiated_by": str(admin.id),
        "reference": "Wire #42",
        "created_at": None,
        "completed_at": None,
    }
    entries = await _rows(
        resources,
        "SELECT a.is_system, e.direction, e.amount, e.balance_after "
        "FROM ledger_entries e JOIN accounts a ON a.id = e.account_id "
        "WHERE e.transaction_id = :tx ORDER BY e.direction",  # enum order: DEBIT, CREDIT
        tx=body["transaction"]["id"],
    )
    assert entries == [
        (True, "DEBIT", Decimal("250.7500"), Decimal("-250.7500")),  # treasury
        (False, "CREDIT", Decimal("250.7500"), Decimal("250.7500")),  # customer
    ]


async def test_random_sequence_of_deposits_keeps_the_books_balanced(
    client: AsyncClient, resources: AppResources, admin: LoggedInUser
) -> None:
    rng = random.Random(20261216)  # noqa: S311 - deterministic test data, not crypto
    accounts = [
        (await create_customer_account(resources, currency))[1]
        for currency in ("TRY", "TRY", "USD", "EUR")
    ]
    expected: dict[uuid.UUID, Decimal] = dict.fromkeys(accounts, Decimal(0))
    for _ in range(30):
        account_id = rng.choice(accounts)
        amount = Decimal(rng.randint(1, 10_000_000)) / 10_000
        await deposit(client, admin, account_id, str(amount))
        expected[account_id] += amount

    for account_id, total in expected.items():
        assert await _balance(resources, account_id) == total
    # The healthy_ledger guard then reconciles the whole ledger.


# ---------------------------------------------------------------- concurrency


async def test_first_deposits_in_a_new_currency_create_exactly_one_treasury(
    client: AsyncClient, resources: AppResources, admin: LoggedInUser
) -> None:
    accounts = [(await create_customer_account(resources, "GBP"))[1] for _ in range(20)]

    responses = await asyncio.gather(
        *(
            client.post(_url(account_id), json={"amount": "10"}, headers=admin.headers)
            for account_id in accounts
        )
    )

    assert [r.status_code for r in responses] == [201] * 20
    treasuries = await _rows(
        resources, "SELECT balance FROM accounts WHERE is_system AND currency = 'GBP'"
    )
    assert treasuries == [(Decimal("-200.0000"),)]


async def test_concurrent_deposits_to_one_account_lose_no_update(
    client: AsyncClient, resources: AppResources, admin: LoggedInUser
) -> None:
    _, account_id = await create_customer_account(resources, "USD")
    amounts = [Decimal(n) + Decimal("0.0001") for n in range(1, 21)]

    responses = await asyncio.gather(
        *(
            client.post(_url(account_id), json={"amount": str(a)}, headers=admin.headers)
            for a in amounts
        )
    )

    assert {r.status_code for r in responses} == {201}
    assert await _balance(resources, account_id) == sum(amounts)
    seqs = await _rows(
        resources,
        "SELECT entry_seq FROM ledger_entries WHERE account_id = :id ORDER BY entry_seq",
        id=account_id,
    )
    assert [seq for (seq,) in seqs] == list(range(1, 21))


# ---------------------------------------------------------------- rules


async def test_frozen_account_rejects_deposits(
    client: AsyncClient, resources: AppResources, admin: LoggedInUser
) -> None:
    _, account_id = await create_customer_account(resources)
    await client.patch(
        f"/api/v1/admin/accounts/{account_id}/status",
        json={"status": "FROZEN"},
        headers=admin.headers,
    )

    response = await client.post(_url(account_id), json={"amount": "5"}, headers=admin.headers)

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "account_not_active"
    assert await _balance(resources, account_id) == 0


async def test_closed_account_rejects_deposits(
    client: AsyncClient, resources: AppResources, admin: LoggedInUser
) -> None:
    _, account_id = await create_customer_account(resources)
    async with resources.engine.begin() as connection:
        await connection.execute(
            text("UPDATE accounts SET status = 'CLOSED' WHERE id = :id"), {"id": account_id}
        )

    response = await client.post(_url(account_id), json={"amount": "5"}, headers=admin.headers)

    assert response.json()["error"]["code"] == "account_not_active"


async def test_amount_above_configured_limit_is_rejected(
    client: AsyncClient, resources: AppResources, admin: LoggedInUser
) -> None:
    _, account_id = await create_customer_account(resources)

    response = await client.post(
        _url(account_id), json={"amount": "1000000.0001"}, headers=admin.headers
    )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "amount_exceeds_limit"


@pytest.mark.parametrize("amount", [10.5, 10, "0", "-5", "1.00001", "abc"])
async def test_invalid_amounts_are_rejected(
    client: AsyncClient, resources: AppResources, admin: LoggedInUser, amount: object
) -> None:
    _, account_id = await create_customer_account(resources)

    response = await client.post(_url(account_id), json={"amount": amount}, headers=admin.headers)

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


async def test_unknown_and_treasury_accounts_cannot_be_deposited_into(
    client: AsyncClient, resources: AppResources, admin: LoggedInUser
) -> None:
    _, account_id = await create_customer_account(resources, "EUR")
    await deposit(client, admin, account_id, "1")
    [(treasury_id,)] = await _rows(resources, "SELECT id FROM accounts WHERE is_system")

    for target in (uuid.uuid4(), str(treasury_id)):
        response = await client.post(_url(target), json={"amount": "1"}, headers=admin.headers)
        assert response.status_code == 404


@pytest.mark.parametrize("role", [Role.USER, Role.ANALYST])
async def test_non_admins_cannot_use_admin_endpoints(
    client: AsyncClient, resources: AppResources, role: Role
) -> None:
    actor = await signed_in(client, f"{role.lower()}@finguard.io", role, resources)
    _, account_id = await create_customer_account(resources)

    responses = [
        await client.post(_url(account_id), json={"amount": "1"}, headers=actor.headers),
        await client.patch(
            f"/api/v1/admin/accounts/{account_id}/status",
            json={"status": "FROZEN"},
            headers=actor.headers,
        ),
    ]

    assert [r.status_code for r in responses] == [403, 403]
