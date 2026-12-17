"""Small API helpers shared by integration tests."""

import uuid
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from httpx import AsyncClient, Response
from sqlalchemy import text

from app.core.resources import AppResources
from app.db.base import utcnow
from app.models.account import Account
from app.models.account_stats import AccountStats
from app.models.enums import Role, TransactionStatus, TransactionType
from app.models.transaction import Transaction
from app.models.user import User
from app.repositories.unit_of_work import UnitOfWork
from app.services.ledger import post_double_entry
from app.services.ledger_integrity import Discrepancy, LedgerIntegrityService

PASSWORD = "correct horse battery staple"


@dataclass(frozen=True, slots=True)
class LoggedInUser:
    id: uuid.UUID
    email: str
    access_token: str
    refresh_token: str

    @property
    def headers(self) -> dict[str, str]:
        return bearer(self.access_token)


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def register(client: AsyncClient, email: str, password: str = PASSWORD) -> uuid.UUID:
    response = await client.post(
        "/api/v1/auth/register", json={"email": email, "password": password}
    )
    assert response.status_code == 201, response.text
    return uuid.UUID(response.json()["id"])


async def login(client: AsyncClient, email: str, password: str = PASSWORD) -> dict[str, str]:
    response = await client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    tokens: dict[str, str] = response.json()
    return tokens


async def deposit(
    client: AsyncClient, admin: LoggedInUser, account_id: uuid.UUID | str, amount: str
) -> dict[str, Any]:
    response = await client.post(
        f"/api/v1/admin/accounts/{account_id}/deposit",
        json={"amount": amount},
        headers=admin.headers,
    )
    assert response.status_code == 201, response.text
    body: dict[str, Any] = response.json()
    return body


async def set_role(resources: AppResources, user_id: uuid.UUID, role: Role) -> None:
    async with resources.engine.begin() as connection:
        await connection.execute(
            text("UPDATE users SET role = :role WHERE id = :id"),
            {"role": role.value, "id": user_id},
        )


async def signed_in(
    client: AsyncClient,
    email: str,
    role: Role = Role.USER,
    resources: AppResources | None = None,
) -> LoggedInUser:
    """Register + (optionally) assign a role + log in."""
    user_id = await register(client, email)
    if role is not Role.USER:
        assert resources is not None, "assigning a role needs database access"
        await set_role(resources, user_id, role)
    tokens = await login(client, email)
    return LoggedInUser(user_id, email, tokens["access_token"], tokens["refresh_token"])


async def create_customer_account(
    resources: AppResources, currency: str = "TRY"
) -> tuple[uuid.UUID, uuid.UUID]:
    """Insert a user and an account directly (no argon2 round-trip): (user_id, account_id)."""
    async with resources.session_factory() as session:
        user = User(email=f"{uuid.uuid4().hex}@finguard.io", password_hash="not-a-real-hash")
        session.add(user)
        await session.flush()
        account = Account(owner_id=user.id, currency=currency, stats=AccountStats())
        session.add(account)
        await session.commit()
        return user.id, account.id


async def open_funded_account(
    client: AsyncClient,
    resources: AppResources,
    owner: LoggedInUser,
    amount: str,
    currency: str = "TRY",
) -> uuid.UUID:
    """Open an account through the API for ``owner`` and fund it from the treasury."""
    response = await client.post(
        "/api/v1/accounts", json={"currency": currency}, headers=owner.headers
    )
    assert response.status_code == 201, response.text
    account_id = uuid.UUID(response.json()["id"])
    if Decimal(amount) > 0:
        await credit_from_treasury(resources, account_id, amount)
    return account_id


async def post_transfer(
    client: AsyncClient,
    sender: LoggedInUser,
    source: uuid.UUID,
    destination: uuid.UUID,
    amount: str,
    key: str | None = None,
    headers: dict[str, str] | None = None,
) -> Response:
    return await client.post(
        "/api/v1/transfers",
        json={
            "source_account_id": str(source),
            "destination_account_id": str(destination),
            "amount": amount,
        },
        headers={
            **sender.headers,
            "Idempotency-Key": key or f"key-{uuid.uuid4()}",
            **(headers or {}),
        },
    )


async def balances(resources: AppResources, *account_ids: uuid.UUID) -> list[Decimal]:
    async with resources.engine.connect() as connection:
        rows = await connection.execute(
            text("SELECT id, balance FROM accounts WHERE id = ANY(:ids)"),
            {"ids": list(account_ids)},
        )
        by_id = {row[0]: row[1] for row in rows.all()}
    return [by_id[account_id] for account_id in account_ids]


async def scalar(resources: AppResources, sql: str, **params: object) -> Any:
    async with resources.engine.connect() as connection:
        return (await connection.execute(text(sql), params)).scalar_one()


async def verify_ledger(resources: AppResources) -> list[Discrepancy]:
    async with resources.session_factory() as session:
        return await LedgerIntegrityService(UnitOfWork(session)).verify_all()


async def credit_from_treasury(
    resources: AppResources, account_id: uuid.UUID, amount: str
) -> uuid.UUID:
    """Move money treasury -> account with the posting primitive; returns the treasury id."""
    async with resources.session_factory() as session:
        uow = UnitOfWork(session)
        target = await uow.accounts.get(account_id)
        assert target is not None
        treasury = await uow.accounts.get_or_create_system_account(target.currency)
        await uow.accounts.get_for_update_ordered([treasury.id, target.id])
        transaction = await uow.transactions.add(
            Transaction(
                type=TransactionType.DEPOSIT,
                status=TransactionStatus.COMPLETED,
                amount=Decimal(amount),
                currency=target.currency,
                source_account_id=treasury.id,
                destination_account_id=target.id,
                initiated_by=target.owner_id,
                completed_at=utcnow(),
            )
        )
        await post_double_entry(uow, transaction, debit=treasury, credit=target)
        await uow.commit()
        return treasury.id
