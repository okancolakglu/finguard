"""Redis client construction and connectivity probe."""

from redis.asyncio import Redis

from app.core.config import Settings


def create_redis_client(settings: Settings) -> Redis:
    password = settings.redis_password.get_secret_value() if settings.redis_password else None
    return Redis(
        host=settings.redis_host,
        port=settings.redis_port,
        db=settings.redis_db,
        password=password,
        decode_responses=True,
        socket_connect_timeout=settings.health_check_timeout_seconds,
        health_check_interval=30,
    )


async def ping_redis(client: Redis) -> None:
    await client.ping()
