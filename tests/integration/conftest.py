"""Integration fixtures: a real app wired to the real PostgreSQL and Redis test services.

Start them with `make test-services` (docker compose --profile test). Values come from
.env.test; real environment variables (e.g. in CI) take precedence.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.config import Settings
from app.main import create_app

ENV_TEST_FILE = Path(__file__).resolve().parents[2] / ".env.test"


@asynccontextmanager
async def app_client(settings: Settings) -> AsyncIterator[AsyncClient]:
    """HTTP client for an app built from ``settings``, with its lifespan running."""
    app = create_app(settings)
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client,
    ):
        yield client


@pytest.fixture
def integration_settings() -> Settings:
    return Settings(_env_file=ENV_TEST_FILE)


@pytest.fixture
async def client(integration_settings: Settings) -> AsyncIterator[AsyncClient]:
    async with app_client(integration_settings) as client:
        yield client
