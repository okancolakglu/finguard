"""Redis client construction and connectivity probe."""

from redis.asyncio import Redis
from redis.asyncio.retry import Retry
from redis.backoff import NoBackoff

from app.core.config import Settings


def create_redis_client(settings: Settings) -> Redis:
    password = settings.redis_password.get_secret_value() if settings.redis_password else None
    return Redis(
        host=settings.redis_host,
        port=settings.redis_port,
        db=settings.redis_db,
        password=password,
        decode_responses=True,
        # Fail fast: Redis is a fast path only (ADR-0013). One immediate retry recovers a
        # stale pooled connection; the client's default backoff would stall requests.
        socket_connect_timeout=settings.redis_socket_timeout_seconds,
        socket_timeout=settings.redis_socket_timeout_seconds,
        retry=Retry(NoBackoff(), retries=1),
        health_check_interval=30,
    )


async def ping_redis(client: Redis) -> None:
    await client.ping()
