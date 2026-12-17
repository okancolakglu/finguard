"""Application settings, loaded and validated from environment variables."""

from decimal import Decimal
from enum import StrEnum
from functools import lru_cache
from ipaddress import IPv4Network, IPv6Network, ip_network
from typing import Literal, Self

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL

LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR"]


class Environment(StrEnum):
    LOCAL = "local"
    TEST = "test"
    PRODUCTION = "production"


class Settings(BaseSettings):
    """Typed configuration. Secrets are SecretStr so they never leak via repr or logs."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        frozen=True,
    )

    app_name: str = "FinGuard"
    environment: Environment = Environment.LOCAL
    log_level: LogLevel = "INFO"
    log_json: bool = True
    # FastAPI debug mode (tracebacks in responses). Refused in production.
    debug: bool = False

    # Comma-separated exact origins allowed by CORS; empty disables cross-origin access.
    cors_allowed_origins: str = ""
    # Comma-separated CIDRs of reverse proxies whose X-Forwarded-For is trusted.
    trusted_proxies: str = ""
    max_request_body_bytes: int = Field(default=65_536, ge=1_024)

    postgres_host: str = "127.0.0.1"
    postgres_port: int = Field(default=5432, ge=1, le=65535)
    postgres_user: str = "finguard"
    postgres_password: SecretStr
    postgres_db: str = "finguard"
    db_pool_size: int = Field(default=10, ge=1)
    db_max_overflow: int = Field(default=10, ge=0)
    # Seconds to wait for a pooled connection before failing the request.
    db_pool_timeout_seconds: float = Field(default=5.0, gt=0)
    # Recycle connections periodically (load balancers and proxies drop idle ones).
    db_pool_recycle_seconds: int = Field(default=1800, ge=60)
    # Server-side limits per statement and per lock wait. A timed-out request gets
    # 503 with Retry-After: DB_BUSY_RETRY_AFTER_SECONDS.
    db_statement_timeout_ms: int = Field(default=5_000, ge=100)
    db_lock_timeout_ms: int = Field(default=3_000, ge=50)
    db_busy_retry_after_seconds: int = Field(default=1, ge=1)

    redis_host: str = "127.0.0.1"
    redis_port: int = Field(default=6379, ge=1, le=65535)
    redis_db: int = Field(default=0, ge=0, le=15)
    redis_password: SecretStr | None = None
    # Per-command timeout: a hung Redis must not stall requests (idempotency degrades to DB).
    redis_socket_timeout_seconds: float = Field(default=1.0, gt=0)

    health_check_timeout_seconds: float = Field(default=2.0, gt=0)

    # Bearer token for GET /metrics (Prometheus). Unset: the endpoint returns 404.
    metrics_token: SecretStr | None = Field(default=None, min_length=32)

    jwt_secret_key: SecretStr = Field(min_length=32)
    jwt_algorithm: Literal["HS256"] = "HS256"
    jwt_issuer: str = "finguard"
    jwt_audience: str = "finguard-api"
    access_token_ttl_minutes: int = Field(default=15, ge=1, le=60)
    refresh_token_ttl_days: int = Field(default=7, ge=1, le=90)

    # Upper bound for a single admin deposit (simulated top-up), in account currency.
    max_deposit_amount: Decimal = Field(default=Decimal(1_000_000), gt=0, decimal_places=4)
    # Upper bound for a single customer transfer, in account currency.
    max_transfer_amount: Decimal = Field(default=Decimal(100_000), gt=0, decimal_places=4)

    # Idempotency (ADR-0013): in-flight lock, completed-response cache, 409 Retry-After.
    idempotency_lock_ttl_seconds: int = Field(default=60, ge=1)
    idempotency_response_ttl_seconds: int = Field(default=86_400, ge=60)
    idempotency_retry_after_seconds: int = Field(default=1, ge=1)

    # Sliding-window rate limits (ADR-0020). API/TRANSFER are per user, AUTH/LOGIN per IP.
    rate_limit_enabled: bool = True
    rate_limit_api_limit: int = Field(default=120, ge=1)
    rate_limit_api_window_seconds: int = Field(default=60, ge=1)
    rate_limit_transfer_limit: int = Field(default=20, ge=1)
    rate_limit_transfer_window_seconds: int = Field(default=60, ge=1)
    rate_limit_auth_limit: int = Field(default=30, ge=1)
    rate_limit_auth_window_seconds: int = Field(default=60, ge=1)
    rate_limit_login_limit: int = Field(default=10, ge=1)
    rate_limit_login_window_seconds: int = Field(default=60, ge=1)

    # Failed-login lockout per (email, client IP); the window starts at the first failure.
    login_lockout_enabled: bool = True
    login_lockout_threshold: int = Field(default=5, ge=1)
    login_lockout_window_seconds: int = Field(default=900, ge=1)

    fraud_flag_threshold: int = Field(default=40, ge=0, le=100)
    fraud_reject_threshold: int = Field(default=80, ge=0, le=100)

    # Fraud rules (ADR-0015). Each rule: on/off switch, parameters, weight (score if hit).
    # Defaults: one hit lands in FLAGGED (40-79), any two reach REJECTED (>= 80).
    fraud_velocity_enabled: bool = True
    fraud_velocity_max_transfers: int = Field(default=5, ge=1)
    fraud_velocity_window_seconds: int = Field(default=300, ge=1)
    fraud_velocity_weight: int = Field(default=45, ge=0, le=100)

    fraud_location_enabled: bool = True
    fraud_location_max_distinct: int = Field(default=3, ge=1)
    fraud_location_window_seconds: int = Field(default=300, ge=1)
    fraud_location_weight: int = Field(default=50, ge=0, le=100)

    fraud_amount_enabled: bool = True
    fraud_amount_multiplier: Decimal = Field(default=Decimal(5), gt=1)
    fraud_amount_min_history: int = Field(default=5, ge=1)
    fraud_amount_zscore_min_history: int = Field(default=10, ge=2)
    fraud_amount_zscore_threshold: Decimal = Field(default=Decimal(3), gt=0)
    fraud_amount_weight: int = Field(default=45, ge=0, le=100)

    fraud_new_recipient_enabled: bool = True
    fraud_new_recipient_threshold: Decimal = Field(default=Decimal(5000), gt=0)
    fraud_new_recipient_weight: int = Field(default=40, ge=0, le=100)

    # Background worker (ADR-0024).
    hold_expiry_hours: int = Field(default=24, ge=1)
    hold_expiry_batch_size: int = Field(default=100, ge=1)
    hold_expiry_interval_seconds: int = Field(default=60, ge=1)
    reconciliation_interval_seconds: int = Field(default=300, ge=1)
    # Reconciliation scans the whole ledger; it gets a longer limit than API requests.
    worker_statement_timeout_ms: int = Field(default=300_000, ge=1_000)
    worker_metrics_port: int = Field(default=9100, ge=1, le=65535)

    @field_validator("cors_allowed_origins")
    @classmethod
    def _explicit_origins_only(cls, value: str) -> str:
        if any(
            origin == "*" or not origin.startswith(("http://", "https://"))
            for origin in _split(value)
        ):
            msg = "CORS_ALLOWED_ORIGINS must list explicit http(s) origins, never '*'"
            raise ValueError(msg)
        return value

    @field_validator("trusted_proxies")
    @classmethod
    def _valid_networks(cls, value: str) -> str:
        for network in _split(value):
            ip_network(network, strict=False)  # raises ValueError if malformed
        return value

    @model_validator(mode="after")
    def _check_fraud_thresholds(self) -> Self:
        if self.fraud_flag_threshold >= self.fraud_reject_threshold:
            msg = "FRAUD_FLAG_THRESHOLD must be lower than FRAUD_REJECT_THRESHOLD"
            raise ValueError(msg)
        return self

    @property
    def database_url(self) -> URL:
        """Async SQLAlchemy URL. Its repr masks the password."""
        return URL.create(
            drivername="postgresql+asyncpg",
            username=self.postgres_user,
            password=self.postgres_password.get_secret_value(),
            host=self.postgres_host,
            port=self.postgres_port,
            database=self.postgres_db,
        )

    @property
    def cors_origins(self) -> list[str]:
        return _split(self.cors_allowed_origins)

    @property
    def trusted_proxy_networks(self) -> list[IPv4Network | IPv6Network]:
        return [ip_network(network, strict=False) for network in _split(self.trusted_proxies)]

    @property
    def is_production(self) -> bool:
        return self.environment is Environment.PRODUCTION


def _split(value: str) -> list[str]:
    return [item.strip() for item in value.split(",") if item.strip()]


@lru_cache
def get_settings() -> Settings:
    """Process-wide settings singleton (read once at startup)."""
    return Settings()
