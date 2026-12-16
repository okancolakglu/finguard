import uuid

import pytest

from app import cli
from app.core.config import Settings
from app.core.exceptions import EmailAlreadyRegisteredError
from tests.unit.conftest import make_settings

ADMIN_ID = uuid.UUID("0b3d5a3e-8f0c-4c1e-9d55-2f8a3b1c7e01")
SECRET_PASSWORD = "a-very-secret-admin-password"


@pytest.fixture(autouse=True)
def _env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cli, "get_settings", make_settings)
    monkeypatch.setenv("ADMIN_PASSWORD", SECRET_PASSWORD)


def test_create_admin_command_reads_password_from_env(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    received: dict[str, str] = {}

    async def fake_create_admin(_settings: Settings, email: str, password: str) -> uuid.UUID:
        received.update(email=email, password=password)
        return ADMIN_ID

    monkeypatch.setattr(cli, "create_admin", fake_create_admin)

    exit_code = cli.main(["create-admin", "--email", "root@finguard.io"])

    assert exit_code == 0
    assert received == {"email": "root@finguard.io", "password": SECRET_PASSWORD}
    assert str(ADMIN_ID) in capsys.readouterr().out


def test_create_admin_command_reports_failures_without_leaking_password(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    async def failing_create_admin(_settings: Settings, _email: str, _password: str) -> uuid.UUID:
        raise EmailAlreadyRegisteredError

    monkeypatch.setattr(cli, "create_admin", failing_create_admin)

    exit_code = cli.main(["create-admin", "--email", "root@finguard.io"])

    output = capsys.readouterr()
    assert exit_code == 1
    assert "already exists" in output.err
    assert SECRET_PASSWORD not in output.err + output.out
