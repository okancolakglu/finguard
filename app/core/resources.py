"""Long-lived process resources, created in the app lifespan and closed on shutdown."""

from dataclasses import dataclass

from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.config import Settings
from app.db.session import create_engine
from app.infra.redis import create_redis_client


@dataclass(frozen=True, slots=True)
class AppResources:
    settings: Settings
    engine: AsyncEngine
    redis: Redis

    @classmethod
    def build(cls, settings: Settings) -> "AppResources":
        return cls(
            settings=settings,
            engine=create_engine(settings),
            redis=create_redis_client(settings),
        )

    async def close(self) -> None:
        await self.redis.aclose()
        await self.engine.dispose()
