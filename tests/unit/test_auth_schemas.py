import pytest
from pydantic import ValidationError

from app.schemas.auth import RegisterRequest

STRONG_PASSWORD = "correct horse battery staple"


def test_register_normalizes_email_to_lower_case() -> None:
    request = RegisterRequest(email="Alice.Smith@FinGuard.IO", password=STRONG_PASSWORD)

    assert request.email == "alice.smith@finguard.io"


@pytest.mark.parametrize("password", ["short-pass1", "x" * 129])
def test_register_enforces_password_length(password: str) -> None:
    with pytest.raises(ValidationError, match="password"):
        RegisterRequest(email="alice@finguard.io", password=password)


def test_register_rejects_invalid_email() -> None:
    with pytest.raises(ValidationError, match="email"):
        RegisterRequest(email="not-an-email", password=STRONG_PASSWORD)
