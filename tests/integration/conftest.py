"""Integration fixtures: a real app wired to the real PostgreSQL and Redis test services.

Start them with `make test-services` (docker-compose.test.yml). Values come from
.env.test; real environment variables (e.g. in CI) take precedence.

Isolation: the schema is built once per session by running the real migrations
(downgrade to base, then upgrade to head). After every test all tables are truncated
and Redis is flushed. Truncation (instead of rolling back a wrapping transaction) lets
services commit for real, which the concurrency tests depend on.
"""

from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from app.api.deps import get_fraud_evaluator
from app.core.config import Settings
from app.core.resources import AppResources
from app.db.base import Base
from app.main import create_app
from app.services.fraud.base import FraudAssessment, FraudContext, FraudEvaluator
from tests.integration.helpers import verify_ledger

ROOT = Path(__file__).resolve().parents[2]
ENV_TEST_FILE = ROOT / ".env.test"


@asynccontextmanager
async def app_client(
    settings: Settings, overrides: dict[Callable[..., object], Callable[..., object]] | None = None
) -> AsyncIterator[AsyncClient]:
    """HTTP client for an app built from ``settings``, with its lifespan running."""
    app = create_app(settings)
    app.dependency_overrides.update(overrides or {})
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client,
    ):
        yield client


def alembic_config(settings: Settings) -> Config:
    config = Config(ROOT / "alembic.ini")
    config.attributes["database_url"] = settings.database_url
    return config


@pytest.fixture(scope="session")
def integration_settings() -> Settings:
    return Settings(_env_file=ENV_TEST_FILE)


@pytest.fixture(scope="session", autouse=True)
def _migrated_schema(integration_settings: Settings) -> None:
    config = alembic_config(integration_settings)
    command.downgrade(config, "base")
    command.upgrade(config, "head")


@pytest.fixture
async def resources(integration_settings: Settings) -> AsyncIterator[AppResources]:
    resources = AppResources.build(integration_settings)
    try:
        yield resources
    finally:
        await _reset_state(resources)
        await resources.close()


async def _reset_state(resources: AppResources) -> None:
    tables = ", ".join(table.name for table in Base.metadata.sorted_tables)
    async with resources.engine.begin() as connection:
        await connection.execute(text(f"TRUNCATE {tables} CASCADE"))
    await resources.redis.flushdb()


@pytest.fixture
async def healthy_ledger(resources: AppResources) -> AsyncIterator[None]:
    """After a money-moving test, the books must still reconcile (runs before cleanup)."""
    yield
    assert await verify_ledger(resources) == []


class ScriptedFraudEvaluator:
    """Returns ``score`` for every transfer; tests set it to drive FLAGGED/REJECTED."""

    def __init__(self) -> None:
        self.score = 0
        self.seen: list[FraudContext] = []

    async def evaluate(self, context: FraudContext) -> FraudAssessment:
        self.seen.append(context)
        return FraudAssessment(score=self.score)


@pytest.fixture
def fraud() -> ScriptedFraudEvaluator:
    return ScriptedFraudEvaluator()


@pytest.fixture
async def client(
    integration_settings: Settings, resources: AppResources, fraud: ScriptedFraudEvaluator
) -> AsyncIterator[AsyncClient]:
    # Depends on `resources` so the database is reset after every test using the API.
    del resources
    evaluator: FraudEvaluator = fraud
    async with app_client(integration_settings, {get_fraud_evaluator: lambda: evaluator}) as client:
        yield client
