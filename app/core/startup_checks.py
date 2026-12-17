"""Refuses to start a production deployment with unsafe settings."""

from typing import Final

from app.core.config import Settings

# Values that appear in .env.example or documentation and must never reach production.
_PLACEHOLDERS: Final = frozenset(
    {"replace-with-output-of-openssl-rand-hex-32", "change-me", "changeme", "secret"}
)
# `openssl rand -hex 32` has 16 symbols; far fewer distinct characters means a
# hand-typed or repeated value.
_MIN_DISTINCT_SECRET_CHARACTERS: Final = 10


class InsecureConfigurationError(RuntimeError):
    """Raised at startup. The message names settings, never their values."""


def _weak(secret: str) -> bool:
    return secret.lower() in _PLACEHOLDERS or len(set(secret)) < _MIN_DISTINCT_SECRET_CHARACTERS


def production_problems(settings: Settings) -> list[str]:
    if not settings.is_production:
        return []
    problems = []
    if _weak(settings.jwt_secret_key.get_secret_value()):
        problems.append("JWT_SECRET_KEY is a placeholder or has too little entropy")
    if settings.postgres_password.get_secret_value().lower() in _PLACEHOLDERS:
        problems.append("POSTGRES_PASSWORD is a placeholder")
    if settings.metrics_token is not None and _weak(settings.metrics_token.get_secret_value()):
        problems.append("METRICS_TOKEN is a placeholder or has too little entropy")
    if settings.debug:
        problems.append("DEBUG must be false")
    if settings.log_level == "DEBUG":
        problems.append("LOG_LEVEL must not be DEBUG")
    return problems


def ensure_safe_to_start(settings: Settings) -> None:
    problems = production_problems(settings)
    if problems:
        msg = "Refusing to start in production: " + "; ".join(problems) + "."
        raise InsecureConfigurationError(msg)
