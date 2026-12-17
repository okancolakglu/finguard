"""Background jobs against the real database: hold expiry and ledger reconciliation."""

import asyncio
import contextlib
import socket
import uuid
from datetime import timedelta
from decimal import Decimal
from typing import Any

import httpx
import pytest
from httpx import AsyncClient
from prometheus_client import REGISTRY
from pydantic import SecretStr
from sqlalchemy import text

from app.core.config import Settings
from app.core.resources import AppResources
from app.models.enums import Role
from app.worker import __main__ as worker_main
from app.worker.jobs.hold_expiry import HoldExpiryJob
from app.worker.jobs.reconciliation import ReconciliationJob
from app.worker.locking import exclusive
from tests.fakes import FakeClock
from tests.integration.conftest import ScriptedFraudEvaluator
from tests.integration.helpers import (
    LoggedInUser,
    balances,
    create_customer_account,
    open_funded_account,
    post_transfer,
    scalar,
    signed_in,
)

EXPIRY = timedelta(hours=24)
METRICS_TOKEN = "worker-metrics-token-for-tests-0123456789"


@pytest.fixture
def hold_expiry(resources: AppResources, integration_settings: Settings) -> HoldExpiryJob:
    return HoldExpiryJob(resources.engine, resources.session_factory, integration_settings)


@pytest.fixture
async def alice(client: AsyncClient) -> LoggedInUser:
    return await signed_in(client, "alice@finguard.io")


@pytest.fixture
async def accounts(
    client: AsyncClient, resources: AppResources, alice: LoggedInUser
) -> tuple[uuid.UUID, uuid.UUID]:
    source = await open_funded_account(client, resources, alice, "1000")
    _, destination = await create_customer_account(resources, "TRY")
    return source, destination


async def _flag(
    client: AsyncClient,
    alice: LoggedInUser,
    accounts: tuple[uuid.UUID, uuid.UUID],
    fraud: ScriptedFraudEvaluator,
    amount: str = "100",
) -> str:
    fraud.score = 50
    response = await post_transfer(client, alice, *accounts, amount)
    fraud.score = 0
    assert response.json()["status"] == "FLAGGED"
    return str(response.json()["id"])


async def _row(resources: AppResources, tx_id: str) -> tuple[str, str | None]:
    async with resources.engine.connect() as connection:
        row = (
            await connection.execute(
                text("SELECT status, failure_reason FROM transactions WHERE id = :id"),
                {"id": uuid.UUID(tx_id)},
            )
        ).one()
    return row.status, row.failure_reason


async def _audit_actions(resources: AppResources, tx_id: str) -> list[tuple[Any, ...]]:
    async with resources.engine.connect() as connection:
        rows = await connection.execute(
            text("SELECT action, actor_id, meta FROM audit_logs WHERE entity_id = :id"),
            {"id": uuid.UUID(tx_id)},
        )
        return [tuple(row) for row in rows]


# ---------------------------------------------------------------- hold expiry


@pytest.mark.usefixtures("healthy_ledger")
async def test_an_expired_hold_is_released_and_closed_by_the_system(
    client: AsyncClient,
    resources: AppResources,
    alice: LoggedInUser,
    accounts: tuple[uuid.UUID, uuid.UUID],
    fraud: ScriptedFraudEvaluator,
    clock: FakeClock,
    hold_expiry: HoldExpiryJob,
) -> None:
    tx_id = await _flag(client, alice, accounts, fraud)
    before = await client.get(f"/api/v1/accounts/{accounts[0]}", headers=alice.headers)
    now = clock.current + EXPIRY + timedelta(seconds=1)

    result = await hold_expiry.run_once(now)

    assert (result.processed, result.found, result.skipped) == (1, 1, False)
    assert await _row(resources, tx_id) == ("REJECTED", "HOLD_EXPIRED")
    after = (await client.get(f"/api/v1/accounts/{accounts[0]}", headers=alice.headers)).json()
    assert before.json()["available_balance"] == "900.0000"
    assert (after["balance"], after["held_amount"], after["available_balance"]) == (
        "1000.0000",
        "0.0000",
        "1000.0000",
    )
    assert await balances(resources, accounts[1]) == [Decimal(0)]
    async with resources.engine.connect() as connection:
        alert = (
            await connection.execute(
                text(
                    "SELECT review_status, reviewed_by, reviewed_at, review_note "
                    "FROM fraud_alerts WHERE transaction_id = :id"
                ),
                {"id": uuid.UUID(tx_id)},
            )
        ).one()
    assert (alert.review_status, alert.reviewed_by) == ("EXPIRED", None)
    assert alert.reviewed_at == now
    assert alert.review_note == "Hold expired after 24 h without review."
    [(action, actor, meta)] = await _audit_actions(resources, tx_id)
    assert (action, actor, meta["actor"]) == ("transfer.hold_expired", None, "system")
    seen = await client.get(f"/api/v1/transfers/{tx_id}", headers=alice.headers)
    assert seen.json()["status"] == "REJECTED"


async def test_young_and_reviewed_holds_are_untouched(
    client: AsyncClient,
    resources: AppResources,
    alice: LoggedInUser,
    accounts: tuple[uuid.UUID, uuid.UUID],
    fraud: ScriptedFraudEvaluator,
    clock: FakeClock,
    hold_expiry: HoldExpiryJob,
) -> None:
    analyst = await signed_in(client, "analyst@finguard.io", Role.ANALYST, resources)
    reviewed = await _flag(client, alice, accounts, fraud)
    await client.post(
        f"/api/v1/fraud/transactions/{reviewed}/approve",
        json={"note": "known customer"},
        headers=analyst.headers,
    )
    young = await _flag(client, alice, accounts, fraud)
    created = clock.current

    result = await hold_expiry.run_once(created + EXPIRY - timedelta(minutes=1))

    assert result.processed == 0
    assert await _row(resources, reviewed) == ("COMPLETED", None)
    assert await _row(resources, young) == ("FLAGGED", None)


async def test_running_twice_changes_nothing_the_second_time(
    client: AsyncClient,
    resources: AppResources,
    alice: LoggedInUser,
    accounts: tuple[uuid.UUID, uuid.UUID],
    fraud: ScriptedFraudEvaluator,
    clock: FakeClock,
    hold_expiry: HoldExpiryJob,
) -> None:
    tx_id = await _flag(client, alice, accounts, fraud)
    now = clock.current + EXPIRY * 2

    first = await hold_expiry.run_once(now)
    second = await hold_expiry.run_once(now)

    assert (first.processed, second.processed, second.found) == (1, 0, 0)
    assert len(await _audit_actions(resources, tx_id)) == 1


async def test_concurrent_runs_never_process_a_hold_twice(
    client: AsyncClient,
    resources: AppResources,
    alice: LoggedInUser,
    accounts: tuple[uuid.UUID, uuid.UUID],
    fraud: ScriptedFraudEvaluator,
    clock: FakeClock,
    hold_expiry: HoldExpiryJob,
) -> None:
    ids = [await _flag(client, alice, accounts, fraud, "10") for _ in range(5)]
    now = clock.current + EXPIRY * 2

    results = await asyncio.gather(*(hold_expiry.run_once(now) for _ in range(4)))

    assert sum(result.processed for result in results) == 5
    assert any(result.skipped for result in results)  # the advisory lock turned some away
    for tx_id in ids:
        assert len(await _audit_actions(resources, tx_id)) == 1
    assert await scalar(
        resources, "SELECT held_amount FROM accounts WHERE id = :id", id=accounts[0]
    ) == Decimal(0)


async def test_a_job_whose_lock_is_held_elsewhere_is_skipped(
    resources: AppResources, hold_expiry: HoldExpiryJob, clock: FakeClock
) -> None:
    async with exclusive(resources.engine, hold_expiry.name) as acquired:
        result = await hold_expiry.run_once(clock())

    assert acquired
    assert result.skipped


@pytest.mark.usefixtures("healthy_ledger")
async def test_expiry_racing_analyst_approvals_settles_each_transfer_once(
    client: AsyncClient,
    resources: AppResources,
    alice: LoggedInUser,
    accounts: tuple[uuid.UUID, uuid.UUID],
    fraud: ScriptedFraudEvaluator,
    clock: FakeClock,
    hold_expiry: HoldExpiryJob,
) -> None:
    analyst = await signed_in(client, "analyst@finguard.io", Role.ANALYST, resources)
    ids = [await _flag(client, alice, accounts, fraud, "10") for _ in range(8)]
    now = clock.current + EXPIRY * 2

    async with asyncio.timeout(60):
        # The job expires oldest first; approvals go newest first, so they meet midway.
        job = asyncio.create_task(hold_expiry.run_once(now))
        newest_first = await asyncio.gather(
            *(
                client.post(
                    f"/api/v1/fraud/transactions/{tx_id}/approve",
                    json={"note": "verified by phone"},
                    headers=analyst.headers,
                )
                for tx_id in reversed(ids)
            )
        )
        job_result = await job
    approvals = list(reversed(newest_first))

    approved = expired = 0
    for tx_id, response in zip(ids, approvals, strict=True):
        status, reason = await _row(resources, tx_id)
        if response.status_code == 200:
            assert (status, reason) == ("COMPLETED", None)
            approved += 1
        else:
            assert response.json()["error"]["code"] == "transaction_already_reviewed"
            assert (status, reason) == ("REJECTED", "HOLD_EXPIRED")
            expired += 1
        assert len(await _audit_actions(resources, tx_id)) == 1  # exactly one decision
    assert job_result.found == len(ids)  # the job went for every hold while approvals ran
    assert job_result.processed == expired
    assert approved + expired == len(ids)
    assert await balances(resources, *accounts) == [
        Decimal(1000 - 10 * approved),
        Decimal(10 * approved),
    ]
    assert await scalar(
        resources, "SELECT held_amount FROM accounts WHERE id = :id", id=accounts[0]
    ) == Decimal(0)


# ---------------------------------------------------------------- reconciliation


async def test_reconciliation_reports_a_corrupted_balance_without_fixing_it(
    client: AsyncClient,
    resources: AppResources,
    alice: LoggedInUser,
    accounts: tuple[uuid.UUID, uuid.UUID],
    clock: FakeClock,
) -> None:
    del client, alice
    job = ReconciliationJob(resources.engine, resources.session_factory)
    healthy = await job.run_once(clock())
    healthy_gauge = REGISTRY.get_sample_value("finguard_ledger_discrepancies")

    async with resources.engine.begin() as connection:
        await connection.execute(
            text("UPDATE accounts SET balance = balance + 5 WHERE id = :id"), {"id": accounts[0]}
        )
    corrupted = await job.run_once(clock())

    assert (healthy.found, healthy_gauge) == (0, 0)
    assert corrupted.found >= 1
    assert REGISTRY.get_sample_value("finguard_ledger_discrepancies") == corrupted.found
    assert await balances(resources, accounts[0]) == [Decimal(1005)]  # reported, not fixed


async def test_reconciliation_is_skipped_while_another_replica_runs_it(
    resources: AppResources, clock: FakeClock
) -> None:
    job = ReconciliationJob(resources.engine, resources.session_factory)

    async with exclusive(resources.engine, job.name):
        result = await job.run_once(clock())

    assert result.skipped


# ---------------------------------------------------------------- the worker process


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


async def test_the_worker_runs_its_jobs_and_serves_health_and_metrics(
    integration_settings: Settings, resources: AppResources, monkeypatch: pytest.MonkeyPatch
) -> None:
    del resources  # database reset after the test
    port = _free_port()
    settings = integration_settings.model_copy(
        update={
            "worker_metrics_port": port,
            "metrics_token": SecretStr(METRICS_TOKEN),
            "hold_expiry_interval_seconds": 1,
            "reconciliation_interval_seconds": 1,
        }
    )
    monkeypatch.setattr(worker_main, "get_settings", lambda: settings)
    before = (
        REGISTRY.get_sample_value(
            "finguard_job_runs_total", {"job": "reconciliation", "result": "ok"}
        )
        or 0
    )

    worker = asyncio.create_task(worker_main.main())
    try:
        async with asyncio.timeout(20), httpx.AsyncClient() as http:
            while True:  # the process is external to the test: wait until it is up
                try:
                    live = await http.get(f"http://127.0.0.1:{port}/health/live")
                    break
                except httpx.TransportError:
                    await asyncio.sleep(0.1)
            scrape = await http.get(
                f"http://127.0.0.1:{port}/metrics",
                headers={"Authorization": f"Bearer {METRICS_TOKEN}"},
            )
            unauthorized = await http.get(f"http://127.0.0.1:{port}/metrics")
    finally:
        worker.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await worker

    assert live.json() == {"status": "alive"}
    assert scrape.status_code == 200
    assert "finguard_ledger_discrepancies 0.0" in scrape.text
    assert unauthorized.status_code == 401
    assert unauthorized.json()["error"]["code"] == "invalid_token"
    after = REGISTRY.get_sample_value(
        "finguard_job_runs_total", {"job": "reconciliation", "result": "ok"}
    )
    assert after is not None
    assert after > before
