"""Test doubles shared by unit and integration tests."""

from datetime import UTC, datetime, timedelta


class FakeClock:
    """A controllable clock. Every reading advances by ``tick`` so timestamps stay unique
    and ordered (like a real clock) while windows remain fully deterministic.
    """

    def __init__(
        self, start: datetime | None = None, tick: timedelta = timedelta(milliseconds=1)
    ) -> None:
        self.current = start or datetime.now(UTC)
        self._tick = tick

    def __call__(self) -> datetime:
        reading = self.current
        self.current += self._tick
        return reading

    def advance(self, **delta: float) -> None:
        self.current += timedelta(**delta)
