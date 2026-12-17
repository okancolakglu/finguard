"""Periodic jobs. Each exposes ``run_once(now)`` so it can be tested with any clock."""

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol


@dataclass(frozen=True, slots=True)
class JobResult:
    skipped: bool = False  # another replica held the job's lock
    processed: int = 0
    found: int = 0


class Job(Protocol):
    name: str

    async def run_once(self, now: datetime) -> JobResult: ...
