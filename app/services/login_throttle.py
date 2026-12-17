"""Temporary lockout after repeated failed logins for one email from one IP."""

import hashlib
from typing import Protocol

import structlog
from redis.exceptions import RedisError

from app.core import metrics
from app.core.config import Settings
from app.core.exceptions import LoginLockedOutError

logger = structlog.get_logger(__name__)


class LoginAttemptStore(Protocol):
    async def failures(self, key: str) -> tuple[int, int]: ...
    async def record_failure(self, key: str, window_seconds: int) -> None: ...
    async def clear(self, key: str) -> None: ...


def attempt_key(email: str, ip: str) -> str:
    # Hashed: neither the email address nor the IP is stored in Redis in clear text.
    digest = hashlib.sha256(f"{email.lower()}|{ip}".encode()).hexdigest()
    return f"auth:fail:{digest}"


class LoginThrottle:
    """Counts failures per (email, IP) and locks that pair out for a while.

    The key does not depend on whether the account exists, so a lockout reveals
    nothing about registered emails. Fails open when Redis is unavailable.
    """

    def __init__(self, store: LoginAttemptStore, settings: Settings) -> None:
        self._store = store
        self._settings = settings

    @property
    def _enabled(self) -> bool:
        return self._settings.login_lockout_enabled

    async def ensure_allowed(self, email: str, ip: str) -> None:
        if not self._enabled:
            return
        key = attempt_key(email, ip)
        try:
            count, ttl = await self._store.failures(key)
        except RedisError:
            metrics.REDIS_FAIL_OPEN.labels(component="login_throttle").inc()
            logger.warning("login_throttle_unavailable")
            return
        if count >= self._settings.login_lockout_threshold:
            metrics.LOGIN_LOCKOUTS.inc()
            logger.info("login_locked_out", attempt_key=key[-12:])
            raise LoginLockedOutError(retry_after_seconds=max(ttl, 1))

    async def record_failure(self, email: str, ip: str) -> None:
        if not self._enabled:
            return
        try:
            await self._store.record_failure(
                attempt_key(email, ip), self._settings.login_lockout_window_seconds
            )
        except RedisError:
            metrics.REDIS_FAIL_OPEN.labels(component="login_throttle").inc()
            logger.warning("login_throttle_unavailable")

    async def clear(self, email: str, ip: str) -> None:
        if not self._enabled:
            return
        try:
            await self._store.clear(attempt_key(email, ip))
        except RedisError:
            metrics.REDIS_FAIL_OPEN.labels(component="login_throttle").inc()
            logger.warning("login_throttle_unavailable")
