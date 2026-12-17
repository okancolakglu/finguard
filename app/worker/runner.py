"""Runs each job on its interval, records its outcome and never lets one failure stop
the loop."""

import asyncio

import structlog

from app.core import metrics
from app.core.clock import Clock
from app.worker.jobs import Job, JobResult

logger = structlog.get_logger(__name__)


async def run_job(job: Job, clock: Clock) -> JobResult | None:
    """One run with metrics and logs. Returns None if the job raised."""
    try:
        result = await job.run_once(clock())
    except Exception:
        metrics.JOB_RUNS.labels(job=job.name, result="error").inc()
        logger.exception("job_failed", job=job.name)
        return None
    outcome = "skipped" if result.skipped else "ok"
    metrics.JOB_RUNS.labels(job=job.name, result=outcome).inc()
    logger.info("job_finished", job=job.name, result=outcome, processed=result.processed)
    return result


async def run_forever(job: Job, interval_seconds: float, clock: Clock) -> None:
    while True:
        await run_job(job, clock)
        await asyncio.sleep(interval_seconds)
