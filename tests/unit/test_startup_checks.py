import pytest
from pydantic import SecretStr, ValidationError

from app.core.config import Environment
from app.core.startup_checks import InsecureConfigurationError, ensure_safe_to_start
from tests.unit.conftest import make_settings

STRONG_JWT = "9f1c2e7a4b8d3f60a5e1c9b7d2f4086e3a1b5c7d9e0f2a4b6c8d0e1f3a5b7c9d"


def _production(**overrides: object) -> None:
    values: dict[str, object] = {
        "environment": Environment.PRODUCTION,
        "jwt_secret_key": SecretStr(STRONG_JWT),
        "postgres_password": SecretStr("a-real-database-password"),
        **overrides,
    }
    ensure_safe_to_start(make_settings(**values))


def test_a_well_configured_production_starts() -> None:
    _production()


@pytest.mark.parametrize(
    ("overrides", "problem"),
    [
        (
            {"jwt_secret_key": SecretStr("replace-with-output-of-openssl-rand-hex-32")},
            "JWT_SECRET_KEY",
        ),
        ({"jwt_secret_key": SecretStr("ab" * 20)}, "JWT_SECRET_KEY"),
        ({"postgres_password": SecretStr("change-me")}, "POSTGRES_PASSWORD"),
        ({"debug": True}, "DEBUG"),
        ({"log_level": "DEBUG"}, "LOG_LEVEL"),
    ],
)
def test_production_refuses_unsafe_settings(overrides: dict[str, object], problem: str) -> None:
    with pytest.raises(InsecureConfigurationError, match=problem) as error:
        _production(**overrides)

    for overridden in overrides.values():  # names settings, never echoes values
        if isinstance(overridden, SecretStr):
            assert overridden.get_secret_value() not in str(error.value)


def test_other_environments_are_not_checked() -> None:
    ensure_safe_to_start(make_settings(debug=True, log_level="DEBUG"))


@pytest.mark.parametrize("origins", ["*", "https://ok.example,*", "app.example"])
def test_cors_origins_must_be_explicit(origins: str) -> None:
    with pytest.raises(ValidationError, match="CORS_ALLOWED_ORIGINS"):
        make_settings(cors_allowed_origins=origins)


def test_trusted_proxies_must_be_networks() -> None:
    with pytest.raises(ValidationError):
        make_settings(trusted_proxies="10.0.0.0/8, not-a-network")

    settings = make_settings(trusted_proxies="10.0.0.0/8, 192.168.1.10")
    assert [str(n) for n in settings.trusted_proxy_networks] == ["10.0.0.0/8", "192.168.1.10/32"]
