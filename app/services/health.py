"""Readiness checks: run dependency probes concurrently, each with a timeout."""

import asyncio
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from enum import StrEnum

import structlog

Probe = Callable[[], Awaitable[None]]

logger = structlog.get_logger(__name__)


class ComponentStatus(StrEnum):
    UP = "up"
    DOWN = "down"


@dataclass(frozen=True, slots=True)
class ReadinessReport:
    components: Mapping[str, ComponentStatus]

    @property
    def is_ready(self) -> bool:
        return all(status is ComponentStatus.UP for status in self.components.values())


class HealthService:
    def __init__(self, probes: Mapping[str, Probe], timeout_seconds: float) -> None:
        self._probes = probes
        self._timeout_seconds = timeout_seconds

    async def check_readiness(self) -> ReadinessReport:
        names = list(self._probes)
        statuses = await asyncio.gather(*(self._run(name) for name in names))
        return ReadinessReport(components=dict(zip(names, statuses, strict=True)))

    async def _run(self, name: str) -> ComponentStatus:
        try:
            async with asyncio.timeout(self._timeout_seconds):
                await self._probes[name]()
        except Exception as exc:  # noqa: BLE001 - any probe failure means "down"
            # Log only the type: driver messages can contain hosts or credentials.
            logger.warning("readiness_probe_failed", component=name, error=type(exc).__name__)
            return ComponentStatus.DOWN
        return ComponentStatus.UP
