"""Cross-replica mutual exclusion for jobs with a PostgreSQL advisory lock."""

import zlib
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine


def lock_key(job_name: str) -> int:
    """Stable 32-bit key per job name (fits the bigint advisory-lock key space)."""
    return zlib.crc32(f"finguard.job.{job_name}".encode())


@asynccontextmanager
async def exclusive(engine: AsyncEngine, job_name: str) -> AsyncIterator[bool]:
    """Yields True if this process holds the job's lock for the duration of the block.

    A session-level lock on a dedicated connection: it is released explicitly, and by
    PostgreSQL if the process dies and the connection drops.
    """
    key = lock_key(job_name)
    async with engine.connect() as connection:
        acquired = bool(
            await connection.scalar(text("SELECT pg_try_advisory_lock(:key)"), {"key": key})
        )
        await connection.commit()
        try:
            yield acquired
        finally:
            if acquired:
                await connection.execute(text("SELECT pg_advisory_unlock(:key)"), {"key": key})
                await connection.commit()
