"""Redis sorted set of recent client locations per user (score = epoch milliseconds)."""

from redis.asyncio import Redis


class RedisLocationStore:
    def __init__(self, redis: Redis) -> None:
        self._redis = redis

    async def record_and_read(
        self, key: str, member: str, at_ms: int, window_start_ms: int, ttl_seconds: int
    ) -> list[str]:
        # MULTI/EXEC: one round trip, applied atomically, so concurrent attempts of the
        # same user never see a half-trimmed set.
        async with self._redis.pipeline(transaction=True) as pipe:
            pipe.zremrangebyscore(key, "-inf", f"({window_start_ms}")
            pipe.zadd(key, {member: at_ms})
            pipe.zrangebyscore(key, window_start_ms, "+inf")
            pipe.expire(key, ttl_seconds)
            results = await pipe.execute()
        return [str(member) for member in results[2]]
