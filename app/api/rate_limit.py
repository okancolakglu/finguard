"""Rate-limit dependencies. They run after authentication and before the endpoint, so a
rejected request never reaches the service layer (no idempotency key is consumed and
no database lock is taken)."""

from collections.abc import Awaitable, Callable
from typing import Annotated

import structlog
from fastapi import Depends, Request

from app.api.client_ip import client_ip
from app.api.deps import ClockDep, CurrentUser, ResourcesDep
from app.core import metrics
from app.core.exceptions import RateLimitExceededError
from app.infra.rate_limit_store import RedisRateLimitStore
from app.middleware.rate_limit_headers import STATE_KEY
from app.services.rate_limit import RateLimiter, RateLimitPolicy, RateLimitResult

logger = structlog.get_logger(__name__)


def get_rate_limiter(resources: ResourcesDep) -> RateLimiter:
    return RateLimiter(RedisRateLimitStore(resources.redis), resources.settings)


RateLimiterDep = Annotated[RateLimiter, Depends(get_rate_limiter)]


def _headers(result: RateLimitResult) -> dict[str, str]:
    return {
        "X-RateLimit-Limit": str(result.limit),
        "X-RateLimit-Remaining": str(result.remaining),
        "X-RateLimit-Reset": str(result.reset_after_seconds),
    }


def _record(request: Request, result: RateLimitResult) -> None:
    """Keep the headers of the most restrictive policy applied to this request."""
    current: RateLimitResult | None = getattr(request.state, "rate_limit_result", None)
    if current is None or result.remaining < current.remaining or not result.allowed:
        request.state.rate_limit_result = result
        setattr(request.state, STATE_KEY, _headers(result))


async def _enforce(
    request: Request, limiter: RateLimiter, policy: RateLimitPolicy, subject: str, clock: ClockDep
) -> None:
    result = await limiter.check(policy, subject, clock())
    if result is None:
        return
    _record(request, result)
    if not result.allowed:
        metrics.RATE_LIMITED.labels(policy=policy).inc()
        logger.info("rate_limited", policy=str(policy))
        raise RateLimitExceededError(result.reset_after_seconds)


def limit_per_user(policy: RateLimitPolicy) -> Callable[..., Awaitable[None]]:
    async def dependency(
        request: Request, user: CurrentUser, limiter: RateLimiterDep, clock: ClockDep
    ) -> None:
        await _enforce(request, limiter, policy, f"user:{user.id}", clock)

    return dependency


def limit_per_ip(policy: RateLimitPolicy) -> Callable[..., Awaitable[None]]:
    async def dependency(request: Request, limiter: RateLimiterDep, clock: ClockDep) -> None:
        ip = client_ip(request)
        await _enforce(request, limiter, policy, f"ip:{ip or 'unknown'}", clock)

    return dependency
