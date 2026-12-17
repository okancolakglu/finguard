"""Redis counters of failed logins. No policy decisions here."""

from redis.asyncio import Redis


class RedisLoginAttemptStore:
    """May raise ``redis.exceptions.RedisError``; callers decide how to degrade."""

    def __init__(self, redis: Redis) -> None:
        self._redis = redis

    async def failures(self, key: str) -> tuple[int, int]:
        """(failed attempts, seconds until the counter expires); (0, 0) if none."""
        async with self._redis.pipeline(transaction=False) as pipe:
            pipe.get(key)
            pipe.ttl(key)
            count, ttl = await pipe.execute()
        return int(count or 0), max(int(ttl), 0)

    async def record_failure(self, key: str, window_seconds: int) -> None:
        """Increment; the window starts at the first failure (EXPIRE NX)."""
        async with self._redis.pipeline(transaction=True) as pipe:
            pipe.incr(key)
            pipe.expire(key, window_seconds, nx=True)
            await pipe.execute()

    async def clear(self, key: str) -> None:
        await self._redis.delete(key)
