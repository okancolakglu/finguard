import pytest
from pydantic import SecretStr

from app.core.config import Settings

TEST_JWT_KEY = "unit-test-signing-key-0123456789abcdef"


def make_settings(**overrides: object) -> Settings:
    """Settings isolated from any .env file, with the required secrets filled in."""
    values: dict[str, object] = {
        "postgres_password": SecretStr("pw-123"),
        "jwt_secret_key": SecretStr(TEST_JWT_KEY),
        **overrides,
    }
    return Settings(_env_file=None, **values)  # type: ignore[arg-type]


@pytest.fixture
def settings() -> Settings:
    return make_settings()
