from alembic import command

from app.core.config import Settings
from tests.integration.conftest import alembic_config


def test_models_and_migrations_are_in_sync(integration_settings: Settings) -> None:
    """Fails if a model changed without a matching migration (alembic autogenerate diff)."""
    command.check(alembic_config(integration_settings))
