import pytest
from pydantic import SecretStr, ValidationError

from app.core.config import Settings
from tests.unit.conftest import make_settings


def test_defaults_use_documented_fraud_thresholds(settings: Settings) -> None:
    assert settings.fraud_flag_threshold == 40
    assert settings.fraud_reject_threshold == 80


@pytest.mark.parametrize(("flag", "reject"), [(80, 80), (90, 80)])
def test_flag_threshold_must_be_below_reject_threshold(flag: int, reject: int) -> None:
    with pytest.raises(ValidationError, match="FRAUD_FLAG_THRESHOLD must be lower"):
        make_settings(fraud_flag_threshold=flag, fraud_reject_threshold=reject)


@pytest.mark.parametrize("missing", ["POSTGRES_PASSWORD", "JWT_SECRET_KEY"])
def test_secrets_are_required(monkeypatch: pytest.MonkeyPatch, missing: str) -> None:
    monkeypatch.setenv("POSTGRES_PASSWORD", "pw-123")
    monkeypatch.setenv("JWT_SECRET_KEY", "k" * 32)
    monkeypatch.delenv(missing)

    with pytest.raises(ValidationError, match=missing.lower()):
        Settings(_env_file=None)


def test_jwt_secret_must_be_at_least_32_characters() -> None:
    with pytest.raises(ValidationError, match="jwt_secret_key"):
        make_settings(jwt_secret_key=SecretStr("too-short"))


def test_database_url_uses_asyncpg_and_masks_password() -> None:
    settings = make_settings(postgres_host="db", postgres_port=6543, postgres_db="ledger")

    url = settings.database_url

    assert url.drivername == "postgresql+asyncpg"
    assert (url.host, url.port, url.database) == ("db", 6543, "ledger")
    assert url.password == "pw-123"
    assert "pw-123" not in str(url)
    assert "pw-123" not in repr(settings)
    assert settings.jwt_secret_key.get_secret_value() not in repr(settings)
