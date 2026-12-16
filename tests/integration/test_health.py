from httpx import AsyncClient

from app.core.config import Settings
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
        "checks": {"database": "up", "redis": "up"},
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
        "checks": {"database": "up", "redis": "down"},
    }
