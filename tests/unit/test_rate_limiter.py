from datetime import UTC, datetime

import pytest
import structlog
from redis.exceptions import ConnectionError as RedisConnectionError

from app.infra.rate_limit_store import WindowState
from app.services import rate_limit as rate_limit_module
from app.services.rate_limit import Quota, RateLimiter, RateLimitPolicy, quota_for
from tests.unit.conftest import make_settings

NOW = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
NOW_MS = int(NOW.timestamp() * 1000)


class FakeStore:
    def __init__(self, state: WindowState | Exception) -> None:
        self.state = state
        self.calls: list[tuple[str, dict[str, object]]] = []

    async def hit(
        self, key: str, *, now_ms: int, window_ms: int, limit: int, member: str
    ) -> WindowState:
        self.calls.append(
            (key, {"now_ms": now_ms, "window_ms": window_ms, "limit": limit, "member": member})
        )
        if isinstance(self.state, Exception):
            raise self.state
        return self.state


@pytest.mark.parametrize(
    ("policy", "expected"),
    [
        (RateLimitPolicy.API, Quota(1, 2)),
        (RateLimitPolicy.TRANSFER, Quota(3, 4)),
        (RateLimitPolicy.AUTH, Quota(5, 6)),
        (RateLimitPolicy.LOGIN, Quota(7, 8)),
    ],
)
def test_each_policy_reads_its_own_settings(policy: RateLimitPolicy, expected: Quota) -> None:
    settings = make_settings(
        rate_limit_api_limit=1,
        rate_limit_api_window_seconds=2,
        rate_limit_transfer_limit=3,
        rate_limit_transfer_window_seconds=4,
        rate_limit_auth_limit=5,
        rate_limit_auth_window_seconds=6,
        rate_limit_login_limit=7,
        rate_limit_login_window_seconds=8,
    )

    assert quota_for(policy, settings) == expected


async def test_the_store_gets_the_policy_window_in_milliseconds() -> None:
    store = FakeStore(WindowState(allowed=True, remaining=4, reset_at_ms=NOW_MS + 60_000))
    limiter = RateLimiter(store, make_settings(rate_limit_transfer_limit=5))

    result = await limiter.check(RateLimitPolicy.TRANSFER, "user:1", NOW)

    assert result is not None
    assert (result.allowed, result.limit, result.remaining) == (True, 5, 4)
    assert result.reset_after_seconds == 60
    key, args = store.calls[0]
    assert key == "rl:transfer:user:1"
    assert (args["now_ms"], args["window_ms"], args["limit"]) == (NOW_MS, 60_000, 5)


@pytest.mark.parametrize(
    ("reset_in_ms", "expected_seconds"),
    [(1, 1), (999, 1), (1000, 1), (1001, 2), (0, 1), (-5, 1)],
)
async def test_reset_is_rounded_up_to_whole_seconds_and_never_zero(
    reset_in_ms: int, expected_seconds: int
) -> None:
    store = FakeStore(WindowState(allowed=False, remaining=0, reset_at_ms=NOW_MS + reset_in_ms))
    limiter = RateLimiter(store, make_settings())

    result = await limiter.check(RateLimitPolicy.API, "user:1", NOW)

    assert result is not None
    assert result.reset_after_seconds == expected_seconds


async def test_disabled_limiting_never_touches_redis() -> None:
    store = FakeStore(WindowState(allowed=False, remaining=0, reset_at_ms=NOW_MS))
    limiter = RateLimiter(store, make_settings(rate_limit_enabled=False))

    assert await limiter.check(RateLimitPolicy.API, "user:1", NOW) is None
    assert store.calls == []


async def test_redis_errors_fail_open_with_a_warning(monkeypatch: pytest.MonkeyPatch) -> None:
    limiter = RateLimiter(FakeStore(RedisConnectionError("down")), make_settings())
    monkeypatch.setattr(rate_limit_module, "logger", structlog.get_logger(__name__))

    with structlog.testing.capture_logs() as logs:
        result = await limiter.check(RateLimitPolicy.LOGIN, "ip:203.0.113.7", NOW)

    assert result is None
    assert logs == [{"event": "rate_limit_unavailable", "policy": "login", "log_level": "warning"}]
