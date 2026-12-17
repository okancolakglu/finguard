from datetime import UTC, datetime

import structlog
from prometheus_client import REGISTRY

from app.worker import runner
from app.worker.__main__ import worker_settings
from app.worker.jobs import JobResult
from app.worker.locking import lock_key
from tests.unit.conftest import make_settings

NOW = datetime(2026, 1, 1, tzinfo=UTC)


class FakeJob:
    def __init__(self, name: str, result: JobResult | Exception) -> None:
        self.name = name
        self.result = result
        self.seen: list[datetime] = []

    async def run_once(self, now: datetime) -> JobResult:
        self.seen.append(now)
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


def _runs(job: str, result: str) -> float:
    return REGISTRY.get_sample_value("finguard_job_runs_total", {"job": job, "result": result}) or 0


async def test_each_outcome_is_counted_and_errors_do_not_escape() -> None:
    jobs = {
        "ok": FakeJob("unit_ok", JobResult(processed=2)),
        "skipped": FakeJob("unit_skipped", JobResult(skipped=True)),
        "error": FakeJob("unit_error", RuntimeError("boom")),
    }
    before = {outcome: _runs(job.name, outcome) for outcome, job in jobs.items()}

    with structlog.testing.capture_logs():
        results = {outcome: await runner.run_job(job, lambda: NOW) for outcome, job in jobs.items()}

    assert results["ok"] == JobResult(processed=2)
    assert results["error"] is None
    for outcome, job in jobs.items():
        assert _runs(job.name, outcome) == before[outcome] + 1
        assert job.seen == [NOW]


def test_job_lock_keys_are_stable_and_distinct() -> None:
    assert lock_key("hold_expiry") == lock_key("hold_expiry")
    assert lock_key("hold_expiry") != lock_key("reconciliation")
    assert 0 <= lock_key("hold_expiry") < 2**32


def test_the_worker_gets_its_own_statement_timeout() -> None:
    settings = worker_settings(
        make_settings(db_statement_timeout_ms=5_000, worker_statement_timeout_ms=300_000)
    )

    assert settings.db_statement_timeout_ms == 300_000
