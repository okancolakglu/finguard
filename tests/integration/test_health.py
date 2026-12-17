from httpx import AsyncClient
from sqlalchemy import text

from app.core.config import Settings
from app.core.resources import AppResources
from app.middleware.request_context import REQUEST_ID_HEADER
from tests.integration.conftest import app_client


async def test_liveness(client: AsyncClient) -> None:
    response = await client.get("/api/v1/health/live")

    assert response.status_code == 200
    assert response.json() == {"status": "alive"}
    assert response.headers[REQUEST_ID_HEADER]


async def test_readiness_reports_real_postgres_and_redis_up(client: AsyncClient) -> None:
    response = await client.get("/api/v1/health/ready")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ready",
        "checks": {"database": "up", "redis": "up", "migrations": "up"},
    }


async def test_readiness_is_503_when_redis_is_unreachable(integration_settings: Settings) -> None:
    broken = integration_settings.model_copy(
        update={"redis_port": 1, "health_check_timeout_seconds": 1.0}
    )

    async with app_client(broken) as client:
        response = await client.get("/api/v1/health/ready")

    assert response.status_code == 503
    assert response.json() == {
        "status": "not_ready",
        "checks": {"database": "up", "redis": "down", "migrations": "up"},
    }


async def test_readiness_is_503_when_the_schema_is_not_at_the_migration_head(
    client: AsyncClient, resources: AppResources
) -> None:
    async with resources.engine.begin() as connection:
        head = await connection.scalar(text("SELECT version_num FROM alembic_version"))
        await connection.execute(text("UPDATE alembic_version SET version_num = '0001'"))
    try:
        response = await client.get("/api/v1/health/ready")
    finally:
        async with resources.engine.begin() as connection:
            await connection.execute(
                text("UPDATE alembic_version SET version_num = :head"), {"head": head}
            )

    assert response.status_code == 503
    assert response.json()["checks"]["migrations"] == "down"
