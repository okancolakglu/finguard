import pytest
from pydantic import SecretStr, ValidationError

from app.core.config import Settings


def _settings(**overrides: object) -> Settings:
    return Settings(_env_file=None, postgres_password=SecretStr("pw-123"), **overrides)  # type: ignore[arg-type]


def test_defaults_use_documented_fraud_thresholds() -> None:
    settings = _settings()

    assert settings.fraud_flag_threshold == 40
    assert settings.fraud_reject_threshold == 80


@pytest.mark.parametrize(("flag", "reject"), [(80, 80), (90, 80)])
def test_flag_threshold_must_be_below_reject_threshold(flag: int, reject: int) -> None:
    with pytest.raises(ValidationError, match="FRAUD_FLAG_THRESHOLD must be lower"):
        _settings(fraud_flag_threshold=flag, fraud_reject_threshold=reject)


def test_postgres_password_is_required(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("POSTGRES_PASSWORD", raising=False)

    with pytest.raises(ValidationError, match="postgres_password"):
        Settings(_env_file=None)


def test_database_url_uses_asyncpg_and_masks_password() -> None:
    settings = _settings(postgres_host="db", postgres_port=6543, postgres_db="ledger")

    url = settings.database_url

    assert url.drivername == "postgresql+asyncpg"
    assert url.host == "db"
    assert url.port == 6543
    assert url.database == "ledger"
    assert url.password == "pw-123"
    assert "pw-123" not in str(url)
    assert "pw-123" not in repr(settings)
