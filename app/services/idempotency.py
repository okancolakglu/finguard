"""Idempotency fast path in Redis; the DB unique constraint is the guarantee (ADR-0013).

Redis answers the common cases without touching Postgres: a retry of a completed request
is replayed and a concurrent duplicate gets 409. Redis is an optimisation only: if it is
unreachable, flushed, or a lock expires, the request proceeds and the
UNIQUE(initiated_by, idempotency_key) constraint stops the duplicate in the database.
"""

import hashlib
import json
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Protocol

import structlog
from redis.exceptions import RedisError

from app.core import metrics
from app.core.config import Settings
from app.core.exceptions import IdempotencyKeyInUseError, IdempotencyKeyReusedError

logger = structlog.get_logger(__name__)


class IdempotencyStore(Protocol):
    """Atomic key-value operations; implemented by infra.RedisIdempotencyStore.

    Implementations raise ``redis.exceptions.RedisError`` when the backend is unavailable.
    """

    async def put_if_absent(self, key: str, value: str, ttl_seconds: int) -> str | None: ...

    async def put(self, key: str, value: str, ttl_seconds: int) -> None: ...

    async def delete_if_equals(self, key: str, expected: str) -> bool: ...


class RecordState(StrEnum):
    IN_PROGRESS = "IN_PROGRESS"
    COMPLETED = "COMPLETED"


@dataclass(frozen=True, slots=True)
class StoredResponse:
    """The first response to a request, replayed verbatim for every retry."""

    status_code: int
    body: dict[str, Any]


@dataclass(frozen=True, slots=True)
class Lease:
    """Permission to execute a request. ``lock_value`` is None if Redis was unavailable."""

    redis_key: str
    request_hash: str
    lock_value: str | None


def request_fingerprint(payload: Mapping[str, str | None]) -> str:
    """SHA-256 of the canonical JSON of the business payload (key order independent)."""
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()


def redis_key(user_id: uuid.UUID, idempotency_key: str) -> str:
    # Scoped per user: two clients choosing the same key never collide.
    return f"idem:{user_id}:{idempotency_key}"


class IdempotencyGuard:
    def __init__(self, store: IdempotencyStore, settings: Settings) -> None:
        self._store = store
        self._settings = settings

    async def begin(
        self, user_id: uuid.UUID, idempotency_key: str, request_hash: str
    ) -> Lease | StoredResponse:
        """Acquire the in-flight lock, or replay / reject based on the existing record.

        Raises IdempotencyKeyReusedError (different payload) or IdempotencyKeyInUseError
        (same request still running).
        """
        key = redis_key(user_id, idempotency_key)
        lock_value = json.dumps(
            {"state": RecordState.IN_PROGRESS, "hash": request_hash, "token": uuid.uuid4().hex}
        )
        try:
            existing = await self._store.put_if_absent(
                key, lock_value, self._settings.idempotency_lock_ttl_seconds
            )
        except RedisError:
            metrics.REDIS_FAIL_OPEN.labels(component="idempotency").inc()
            logger.warning("idempotency_redis_unavailable", operation="begin", user_id=str(user_id))
            return Lease(key, request_hash, lock_value=None)
        if existing is None:
            return Lease(key, request_hash, lock_value)
        return self._resolve_existing(json.loads(existing), request_hash)

    def _resolve_existing(self, record: dict[str, Any], request_hash: str) -> StoredResponse:
        if record["hash"] != request_hash:
            raise IdempotencyKeyReusedError
        if record["state"] == RecordState.COMPLETED:
            return StoredResponse(status_code=record["status"], body=record["body"])
        raise IdempotencyKeyInUseError(self._settings.idempotency_retry_after_seconds)

    async def complete(self, lease: Lease, response: StoredResponse) -> None:
        """Cache the final response. Best effort: the database already holds it."""
        record = {
            "state": RecordState.COMPLETED,
            "hash": lease.request_hash,
            "status": response.status_code,
            "body": response.body,
        }
        try:
            await self._store.put(
                lease.redis_key, json.dumps(record), self._settings.idempotency_response_ttl_seconds
            )
        except RedisError:
            metrics.REDIS_FAIL_OPEN.labels(component="idempotency").inc()
            logger.warning("idempotency_redis_unavailable", operation="complete")

    async def abandon(self, lease: Lease) -> None:
        """Release the lock after a failure with no side effects, so the key can be retried."""
        if lease.lock_value is None:
            return
        try:
            await self._store.delete_if_equals(lease.redis_key, lease.lock_value)
        except RedisError:
            # The lock expires on its own after idempotency_lock_ttl_seconds.
            metrics.REDIS_FAIL_OPEN.labels(component="idempotency").inc()
            logger.warning("idempotency_redis_unavailable", operation="abandon")
