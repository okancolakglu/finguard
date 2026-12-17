"""Redis primitives for the idempotency fast path (ADR-0013). No business rules here."""

from pathlib import Path
from typing import Final

from redis.asyncio import Redis

_LUA_DIR: Final = Path(__file__).parent / "lua"


class RedisIdempotencyStore:
    """Atomic operations on idempotency records stored as JSON strings.

    Every method may raise ``redis.exceptions.RedisError``; callers decide how to degrade.
    """

    def __init__(self, redis: Redis) -> None:
        self._redis = redis
        self._delete_if_equals = redis.register_script(
            (_LUA_DIR / "delete_if_equals.lua").read_text(encoding="utf-8")
        )

    async def put_if_absent(self, key: str, value: str, ttl_seconds: int) -> str | None:
        """``SET key value NX GET EX ttl``: one atomic command (Redis >= 7.0).

        Returns None if ``value`` was stored, otherwise the value already present.
        """
        existing = await self._redis.set(key, value, nx=True, get=True, ex=ttl_seconds)
        return None if existing is None else str(existing)

    async def put(self, key: str, value: str, ttl_seconds: int) -> None:
        await self._redis.set(key, value, ex=ttl_seconds)

    async def delete_if_equals(self, key: str, expected: str) -> bool:
        deleted = await self._delete_if_equals(keys=[key], args=[expected])
        return bool(deleted)
