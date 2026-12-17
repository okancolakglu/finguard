"""Rate-limit policies and the fail-open limiter used by the API layer."""

import math
import uuid
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Protocol

import structlog
from redis.exceptions import RedisError

from app.core import metrics
from app.core.config import Settings
from app.infra.rate_limit_store import WindowState

logger = structlog.get_logger(__name__)


class RateLimitPolicy(StrEnum):
    API = "api"  # every authenticated route, per user
    TRANSFER = "transfer"  # POST /transfers, per user (on top of API)
    AUTH = "auth"  # every /auth route, per client IP
    LOGIN = "login"  # POST /auth/login, per client IP (on top of AUTH)


@dataclass(frozen=True, slots=True)
class Quota:
    limit: int
    window_seconds: int


@dataclass(frozen=True, slots=True)
class RateLimitResult:
    policy: RateLimitPolicy
    allowed: bool
    limit: int
    remaining: int
    reset_after_seconds: int  # until the next slot frees up (>= 1)


class WindowStore(Protocol):
    async def hit(
        self, key: str, *, now_ms: int, window_ms: int, limit: int, member: str
    ) -> WindowState: ...


def quota_for(policy: RateLimitPolicy, settings: Settings) -> Quota:
    match policy:
        case RateLimitPolicy.API:
            return Quota(settings.rate_limit_api_limit, settings.rate_limit_api_window_seconds)
        case RateLimitPolicy.TRANSFER:
            return Quota(
                settings.rate_limit_transfer_limit, settings.rate_limit_transfer_window_seconds
            )
        case RateLimitPolicy.AUTH:
            return Quota(settings.rate_limit_auth_limit, settings.rate_limit_auth_window_seconds)
        case RateLimitPolicy.LOGIN:
            return Quota(settings.rate_limit_login_limit, settings.rate_limit_login_window_seconds)


class RateLimiter:
    """Sliding-window limiter. Fails open: if Redis is unavailable the request passes."""

    def __init__(self, store: WindowStore, settings: Settings) -> None:
        self._store = store
        self._settings = settings

    async def check(
        self, policy: RateLimitPolicy, subject: str, now: datetime
    ) -> RateLimitResult | None:
        """Count one request of ``subject`` against ``policy``; None if limiting is off
        or Redis could not be reached."""
        if not self._settings.rate_limit_enabled:
            return None
        quota = quota_for(policy, self._settings)
        now_ms = int(now.timestamp() * 1000)
        try:
            state = await self._store.hit(
                f"rl:{policy}:{subject}",
                now_ms=now_ms,
                window_ms=quota.window_seconds * 1000,
                limit=quota.limit,
                member=uuid.uuid4().hex,
            )
        except RedisError:
            metrics.REDIS_FAIL_OPEN.labels(component="rate_limit").inc()
            logger.warning("rate_limit_unavailable", policy=str(policy))
            return None
        return RateLimitResult(
            policy=policy,
            allowed=state.allowed,
            limit=quota.limit,
            remaining=state.remaining,
            reset_after_seconds=max(math.ceil((state.reset_at_ms - now_ms) / 1000), 1),
        )
