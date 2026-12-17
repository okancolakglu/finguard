"""Redis primitive for sliding-window rate limiting. No policy decisions here."""

from dataclasses import dataclass
from pathlib import Path
from typing import Final

from redis.asyncio import Redis

_LUA_DIR: Final = Path(__file__).parent / "lua"


@dataclass(frozen=True, slots=True)
class WindowState:
    allowed: bool
    remaining: int
    reset_at_ms: int


class RedisRateLimitStore:
    """Atomic sliding window on a sorted set (``lua/sliding_window.lua``).

    The caller passes the current time, so windows are testable with an injected clock.
    May raise ``redis.exceptions.RedisError``; callers decide how to degrade.
    """

    def __init__(self, redis: Redis) -> None:
        self._script = redis.register_script(
            (_LUA_DIR / "sliding_window.lua").read_text(encoding="utf-8")
        )

    async def hit(
        self, key: str, *, now_ms: int, window_ms: int, limit: int, member: str
    ) -> WindowState:
        allowed, remaining, reset_at = await self._script(
            keys=[key], args=[now_ms, window_ms, limit, member]
        )
        return WindowState(
            allowed=bool(allowed), remaining=max(int(remaining), 0), reset_at_ms=int(reset_at)
        )
