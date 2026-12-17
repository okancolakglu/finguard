import pytest
from pydantic import ValidationError

from app.schemas.auth import RegisterRequest

STRONG_PASSWORD = "violet tram signal orchard"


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


@pytest.mark.parametrize(
    ("password", "reason"),
    [
        ("Password1234", "too common"),
        ("CORRECT HORSE BATTERY STAPLE", "too common"),
        ("aaaaaaaaaaaaaaaa", "repetitive"),
        ("abababababababab", "repetitive"),
        ("abcdefghijklmnopq", "sequential"),
        ("bcdefghijklmnopq", "sequential"),
        ("zyxwvutsrqpo", "repetitive or sequential"),
        ("my-alice.smith-secret", "name part of your email"),
    ],
)
def test_register_rejects_weak_passwords(password: str, reason: str) -> None:
    with pytest.raises(ValidationError, match=reason) as error:
        RegisterRequest(email="Alice.Smith@finguard.io", password=password)

    assert error.value.errors()[0]["loc"] == ("password",)


def test_short_email_names_are_not_matched_inside_passwords() -> None:
    request = RegisterRequest(email="al@finguard.io", password="totally unrelated al words")

    assert request.password == "totally unrelated al words"


def test_composition_is_not_required() -> None:
    assert RegisterRequest(email="alice@finguard.io", password="lowercase words only here")
