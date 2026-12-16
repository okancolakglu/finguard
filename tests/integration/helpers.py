"""Small API helpers shared by integration tests."""

import uuid
from dataclasses import dataclass

from httpx import AsyncClient
from sqlalchemy import text

from app.core.resources import AppResources
from app.models.enums import Role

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
