"""Pre-lock signal collection (ADR-0017): the only fraud step that talks to Redis.

Runs once per first execution of a transfer request, before any account row is locked;
never on an idempotent replay or a 409. If Redis is unavailable the signals are marked
unavailable and the location rule is skipped (fail-open, ADR-0016).
"""

import uuid
from datetime import datetime, timedelta
from ipaddress import IPv4Address, IPv6Address, ip_network
from typing import Final, Protocol

import structlog
from redis.exceptions import RedisError

from app.core import metrics
from app.core.config import Settings
from app.services.fraud.base import LocationSignals

logger = structlog.get_logger(__name__)

_IPV4_PREFIX: Final = 24
_IPV6_PREFIX: Final = 48
_FIELD_SEPARATOR: Final = "|"


class LocationEventStore(Protocol):
    async def record_and_read(
        self, key: str, member: str, at_ms: int, window_start_ms: int, ttl_seconds: int
    ) -> list[str]:
        """Atomically trim events older than the window, add this one, return the window."""
        ...


def network_of(ip: IPv4Address | IPv6Address | None) -> str:
    """The /24 (IPv4) or /48 (IPv6) a client is in: a coarse, ISP-level location."""
    if ip is None:
        return ""
    prefix = _IPV4_PREFIX if ip.version == 4 else _IPV6_PREFIX  # noqa: PLR2004
    return str(ip_network(f"{ip}/{prefix}", strict=False))


def _epoch_ms(moment: datetime) -> int:
    return int(moment.timestamp() * 1000)


class LocationSignalCollector:
    def __init__(self, store: LocationEventStore, settings: Settings) -> None:
        self._store = store
        self._settings = settings

    async def collect(
        self,
        user_id: uuid.UUID,
        country: str | None,
        ip: IPv4Address | IPv6Address | None,
        now: datetime,
    ) -> LocationSignals:
        if not self._settings.fraud_location_enabled:
            return LocationSignals.unavailable("rule_disabled")
        window = timedelta(seconds=self._settings.fraud_location_window_seconds)
        # A unique prefix keeps every attempt as its own sorted-set member.
        member = _FIELD_SEPARATOR.join((uuid.uuid4().hex, country or "", network_of(ip)))
        try:
            events = await self._store.record_and_read(
                f"fraud:loc:{user_id}",
                member,
                at_ms=_epoch_ms(now),
                window_start_ms=_epoch_ms(now - window),
                ttl_seconds=self._settings.fraud_location_window_seconds,
            )
        except RedisError:
            metrics.REDIS_FAIL_OPEN.labels(component="fraud_signals").inc()
            logger.warning("fraud_signals_unavailable", signal="location", user_id=str(user_id))
            return LocationSignals.unavailable("redis_unavailable")
        locations = [event.split(_FIELD_SEPARATOR)[1:] for event in events]
        return LocationSignals(
            available=True,
            distinct_countries=len({country for country, _ in locations if country}),
            distinct_networks=len({network for _, network in locations if network}),
        )
