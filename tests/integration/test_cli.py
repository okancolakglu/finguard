import pytest
from httpx import AsyncClient
from pydantic import ValidationError

from app.cli import create_admin
from app.core.config import Settings
from app.core.exceptions import EmailAlreadyRegisteredError
from tests.integration.helpers import PASSWORD, bearer, login


async def test_create_admin_creates_a_usable_admin(
    client: AsyncClient, integration_settings: Settings
) -> None:
    await create_admin(integration_settings, "Root@FinGuard.io", PASSWORD)

    tokens = await login(client, "root@finguard.io")
    me = await client.get("/api/v1/users/me", headers=bearer(tokens["access_token"]))

    assert me.json()["role"] == "ADMIN"


@pytest.mark.usefixtures("resources")  # resets the database afterwards
async def test_create_admin_applies_registration_rules(integration_settings: Settings) -> None:
    with pytest.raises(ValidationError):
        await create_admin(integration_settings, "root@finguard.io", "short")

    await create_admin(integration_settings, "root@finguard.io", PASSWORD)
    with pytest.raises(EmailAlreadyRegisteredError):
        await create_admin(integration_settings, "root@finguard.io", PASSWORD)
