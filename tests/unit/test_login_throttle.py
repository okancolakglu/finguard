import pytest
import structlog
from redis.exceptions import ConnectionError as RedisConnectionError

from app.core.exceptions import LoginLockedOutError
from app.services import login_throttle as throttle_module
from app.services.login_throttle import LoginThrottle, attempt_key
from tests.unit.conftest import make_settings


class FakeStore:
    def __init__(self, count: int = 0, ttl: int = 0, *, broken: bool = False) -> None:
        self.count, self.ttl, self.broken = count, ttl, broken
        self.recorded: list[tuple[str, int]] = []
        self.cleared: list[str] = []

    def _check(self) -> None:
        if self.broken:
            raise RedisConnectionError("down")

    async def failures(self, key: str) -> tuple[int, int]:
        del key
        self._check()
        return self.count, self.ttl

    async def record_failure(self, key: str, window_seconds: int) -> None:
        self._check()
        self.recorded.append((key, window_seconds))

    async def clear(self, key: str) -> None:
        self._check()
        self.cleared.append(key)


def test_the_key_hides_email_and_ip_and_ignores_email_case() -> None:
    key = attempt_key("Alice@FinGuard.io", "203.0.113.7")

    assert key == attempt_key("alice@finguard.io", "203.0.113.7")
    assert key != attempt_key("alice@finguard.io", "203.0.113.8")
    assert "alice" not in key
    assert "203.0.113.7" not in key


async def test_locks_out_at_the_threshold_with_the_remaining_window() -> None:
    settings = make_settings(login_lockout_threshold=5)

    await LoginThrottle(FakeStore(count=4, ttl=600), settings).ensure_allowed("a@b.io", "ip")
    with pytest.raises(LoginLockedOutError) as error:
        await LoginThrottle(FakeStore(count=5, ttl=600), settings).ensure_allowed("a@b.io", "ip")

    assert error.value.retry_after_seconds == 600
    assert error.value.code == "too_many_login_attempts"


async def test_failures_are_recorded_with_the_configured_window() -> None:
    store = FakeStore()
    throttle = LoginThrottle(store, make_settings(login_lockout_window_seconds=900))

    await throttle.record_failure("a@b.io", "ip")
    await throttle.clear("a@b.io", "ip")

    assert store.recorded == [(attempt_key("a@b.io", "ip"), 900)]
    assert store.cleared == [attempt_key("a@b.io", "ip")]


async def test_disabled_lockout_never_touches_redis() -> None:
    store = FakeStore(count=99, broken=True)
    throttle = LoginThrottle(store, make_settings(login_lockout_enabled=False))

    await throttle.ensure_allowed("a@b.io", "ip")
    await throttle.record_failure("a@b.io", "ip")
    await throttle.clear("a@b.io", "ip")


async def test_redis_errors_fail_open(monkeypatch: pytest.MonkeyPatch) -> None:
    throttle = LoginThrottle(FakeStore(broken=True), make_settings())
    monkeypatch.setattr(throttle_module, "logger", structlog.get_logger(__name__))

    with structlog.testing.capture_logs() as logs:
        await throttle.ensure_allowed("a@b.io", "ip")
        await throttle.record_failure("a@b.io", "ip")
        await throttle.clear("a@b.io", "ip")

    assert [log["event"] for log in logs] == ["login_throttle_unavailable"] * 3
