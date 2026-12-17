import uuid
from datetime import UTC, datetime, timedelta
from ipaddress import ip_address

import pytest
from redis.exceptions import TimeoutError as RedisTimeoutError

from app.core.config import Settings
from app.services.fraud.base import LocationSignals
from app.services.fraud.signals import LocationSignalCollector, network_of
from tests.unit.conftest import make_settings

NOW = datetime(2026, 12, 17, 12, 0, tzinfo=UTC)
USER = uuid.UUID(int=7)


class FakeLocationStore:
    """Sorted-set semantics in memory: trim by window, add, read the window."""

    def __init__(self, *, down: bool = False) -> None:
        self.events: dict[str, dict[str, int]] = {}
        self.ttl: int | None = None
        self.down = down

    async def record_and_read(
        self, key: str, member: str, at_ms: int, window_start_ms: int, ttl_seconds: int
    ) -> list[str]:
        if self.down:
            raise RedisTimeoutError
        events = self.events.setdefault(key, {})
        for old in [m for m, score in events.items() if score < window_start_ms]:
            del events[old]
        events[member] = at_ms
        self.ttl = ttl_seconds
        return list(events)


@pytest.mark.parametrize(
    ("ip", "network"),
    [
        ("203.0.113.77", "203.0.113.0/24"),
        ("2001:db8:abcd:12::1", "2001:db8:abcd::/48"),
        (None, ""),
    ],
)
def test_network_is_a_coarse_location(ip: str | None, network: str) -> None:
    assert network_of(ip_address(ip) if ip else None) == network


async def test_counts_distinct_countries_and_networks_in_the_window(settings: Settings) -> None:
    store = FakeLocationStore()
    collector = LocationSignalCollector(store, settings)
    visits = [("TR", "10.0.1.5"), ("TR", "10.0.1.9"), ("DE", "10.0.2.1"), (None, None)]

    for offset, (country, ip) in enumerate(visits):
        signals = await collector.collect(
            USER, country, ip_address(ip) if ip else None, NOW + timedelta(seconds=offset)
        )

    assert signals == LocationSignals(True, distinct_countries=2, distinct_networks=2)
    assert store.ttl == settings.fraud_location_window_seconds


async def test_events_older_than_the_window_are_forgotten(settings: Settings) -> None:
    collector = LocationSignalCollector(FakeLocationStore(), settings)
    window = timedelta(seconds=settings.fraud_location_window_seconds)

    await collector.collect(USER, "FR", None, NOW)
    at_edge = await collector.collect(USER, "IT", None, NOW + window)  # FR still inside
    after = await collector.collect(USER, "ES", None, NOW + window + timedelta(milliseconds=1))

    assert at_edge.distinct_countries == 2
    assert after.distinct_countries == 2  # FR dropped, IT and ES remain


async def test_unavailable_redis_makes_signals_unavailable(settings: Settings) -> None:
    collector = LocationSignalCollector(FakeLocationStore(down=True), settings)

    signals = await collector.collect(USER, "TR", None, NOW)

    assert signals == LocationSignals.unavailable("redis_unavailable")


async def test_nothing_is_recorded_when_the_rule_is_disabled() -> None:
    store = FakeLocationStore()
    collector = LocationSignalCollector(store, make_settings(fraud_location_enabled=False))

    signals = await collector.collect(USER, "TR", None, NOW)

    assert not signals.available
    assert store.events == {}
