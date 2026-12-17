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

from app.api.deps import get_clock, get_fraud_evaluator
from app.core.config import Settings
from app.core.resources import AppResources
from app.db.base import Base
from app.main import create_app
from app.services.fraud.base import (
    FraudContext,
    FraudDecision,
    FraudEvaluator,
    RuleResult,
    decide,
)
from app.services.fraud.registry import build_fraud_engine
from tests.fakes import FakeClock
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
    """Fraud evaluator for API tests.

    ``score`` set (default 0): every transfer gets that score and no rule results, so
    transfer-mechanics tests are not influenced by the rules. ``score = None``: the real
    rule engine decides (fraud scenario tests).
    """

    def __init__(self, settings: Settings) -> None:
        self.score: int | None = 0
        self.seen: list[FraudContext] = []
        self._settings = settings
        self._engine = build_fraud_engine(settings)

    async def evaluate(self, context: FraudContext) -> FraudDecision:
        self.seen.append(context)
        if self.score is None:
            return await self._engine.evaluate(context)
        # One synthetic rule result, so FLAGGED/REJECTED transfers get an alert row.
        result = RuleResult("SCRIPTED", triggered=self.score > 0, score=self.score)
        return FraudDecision(self.score, decide(self.score, self._settings), (result,))


@pytest.fixture
def fraud(integration_settings: Settings) -> ScriptedFraudEvaluator:
    return ScriptedFraudEvaluator(integration_settings)


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
async def client(
    integration_settings: Settings,
    resources: AppResources,
    fraud: ScriptedFraudEvaluator,
    clock: FakeClock,
) -> AsyncIterator[AsyncClient]:
    # Depends on `resources` so the database is reset after every test using the API.
    del resources
    evaluator: FraudEvaluator = fraud
    overrides: dict[Callable[..., object], Callable[..., object]] = {
        get_fraud_evaluator: lambda: evaluator,
        get_clock: lambda: clock,
    }
    async with app_client(integration_settings, overrides) as client:
        yield client
