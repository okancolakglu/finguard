import uuid

from httpx import AsyncClient

from app.core.resources import AppResources
from app.models.enums import Role
from tests.integration.helpers import signed_in


def _role_url(user_id: uuid.UUID) -> str:
    return f"/api/v1/users/{user_id}/role"


async def test_admin_can_change_a_users_role(client: AsyncClient, resources: AppResources) -> None:
    admin = await signed_in(client, "admin@finguard.io", Role.ADMIN, resources)
    target = await signed_in(client, "nina@finguard.io")

    response = await client.patch(
        _role_url(target.id), json={"role": "ANALYST"}, headers=admin.headers
    )

    assert response.status_code == 200
    assert response.json()["role"] == "ANALYST"
    me = await client.get("/api/v1/users/me", headers=target.headers)
    assert me.json()["role"] == "ANALYST"  # effective immediately, same access token


async def test_non_admins_cannot_change_roles(client: AsyncClient, resources: AppResources) -> None:
    analyst = await signed_in(client, "oscar@finguard.io", Role.ANALYST, resources)
    user = await signed_in(client, "paul@finguard.io")

    for actor in (analyst, user):
        response = await client.patch(
            _role_url(user.id), json={"role": "ADMIN"}, headers=actor.headers
        )
        assert response.status_code == 403
        assert response.json()["error"]["code"] == "permission_denied"


async def test_admin_cannot_change_own_role(client: AsyncClient, resources: AppResources) -> None:
    admin = await signed_in(client, "quinn@finguard.io", Role.ADMIN, resources)

    response = await client.patch(_role_url(admin.id), json={"role": "USER"}, headers=admin.headers)

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "cannot_change_own_role"


async def test_changing_role_of_unknown_user_is_404(
    client: AsyncClient, resources: AppResources
) -> None:
    admin = await signed_in(client, "rita@finguard.io", Role.ADMIN, resources)

    response = await client.patch(
        _role_url(uuid.uuid4()), json={"role": "ANALYST"}, headers=admin.headers
    )

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "user_not_found"
