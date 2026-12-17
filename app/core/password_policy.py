"""Password policy in the spirit of NIST SP 800-63B: length and a blocklist, no
composition rules (they push people towards predictable patterns like "Password1!").

Checked at registration only; an existing password can always be used to log in.
"""

from functools import cache
from importlib.resources import files
from itertools import pairwise
from typing import Final

PASSWORD_MIN_LENGTH: Final = 12
# The upper bound caps the hashing work an attacker can force per request.
PASSWORD_MAX_LENGTH: Final = 128
_MIN_DISTINCT_CHARACTERS: Final = 4
_MIN_EMAIL_NAME_LENGTH: Final = 3


@cache
def common_passwords() -> frozenset[str]:
    text = files("app.core.data").joinpath("common_passwords.txt").read_text(encoding="utf-8")
    return frozenset(
        line.strip() for line in text.splitlines() if line.strip() and not line.startswith("#")
    )


def _is_sequential(password: str) -> bool:
    steps = {ord(b) - ord(a) for a, b in pairwise(password)}
    return steps in ({1}, {-1})


def password_problem(password: str, email: str) -> str | None:
    """Why ``password`` is not acceptable for the account ``email``, or None."""
    lowered = password.lower()
    if lowered in common_passwords():
        return "This password is too common."
    if len(set(lowered)) < _MIN_DISTINCT_CHARACTERS or _is_sequential(lowered):
        return "This password is too repetitive or sequential."
    email_name = email.split("@", 1)[0].lower()
    if len(email_name) >= _MIN_EMAIL_NAME_LENGTH and email_name in lowered:
        return "The password must not contain the name part of your email address."
    return None
