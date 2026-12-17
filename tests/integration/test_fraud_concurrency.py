"""Races around review and holds, and the "no network call under a row lock" rule."""

import asyncio
import uuid
from collections import Counter
from collections.abc import Awaitable, Callable, Coroutine
from decimal import Decimal
from typing import Any

import pytest
from httpx import AsyncClient, Response
from redis.asyncio.client import Pipeline, Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.resources import AppResources
from app.models.enums import Role
from app.repositories.account import AccountRepository
from app.repositories.unit_of_work import UnitOfWork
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

pytestmark = pytest.mark.usefixtures("healthy_ledger")

DEADLINE_SECONDS = 60


async def _gather(*requests: Coroutine[Any, Any, Response]) -> list[Response]:
    async with asyncio.timeout(DEADLINE_SECONDS):
        return list(await asyncio.gather(*requests))


@pytest.fixture
async def alice(client: AsyncClient) -> LoggedInUser:
    return await signed_in(client, "alice@finguard.io")


async def _flag(
    client: AsyncClient,
    sender: LoggedInUser,
    source: uuid.UUID,
    destination: uuid.UUID,
    fraud: ScriptedFraudEvaluator,
    amount: str,
) -> str:
    fraud.score = 55
    response = await post_transfer(client, sender, source, destination, amount)
    fraud.score = 0
    assert response.json()["status"] == "FLAGGED"
    return str(response.json()["id"])


def _review(client: AsyncClient, reviewer: LoggedInUser, tx_id: str, action: str) -> Any:
    return client.post(
        f"/api/v1/fraud/transactions/{tx_id}/{action}",
        json={"note": "concurrent review"},
        headers=reviewer.headers,
    )


async def test_concurrent_reviews_decide_exactly_once(
    client: AsyncClient,
    resources: AppResources,
    alice: LoggedInUser,
    fraud: ScriptedFraudEvaluator,
) -> None:
    analysts = [
        await signed_in(client, f"analyst{n}@finguard.io", Role.ANALYST, resources)
        for n in range(3)
    ]
    source = await open_funded_account(client, resources, alice, "500")
    _, destination = await create_customer_account(resources, "TRY")
    tx_id = await _flag(client, alice, source, destination, fraud, "200")
    actions = ["approve", "reject"] * 3

    responses = await _gather(
        *(_review(client, analysts[n % 3], tx_id, a) for n, a in enumerate(actions))
    )

    deciding = [r for r in responses if r.status_code == 200 and not r.json()["already_reviewed"]]
    assert len(deciding) == 1
    winner = deciding[0].json()["transaction"]["status"]
    winning_action = "approve" if winner == "COMPLETED" else "reject"
    for action, response in zip(actions, responses, strict=True):
        if action == winning_action:
            assert response.status_code == 200  # the decider, or a side-effect-free repeat
        else:
            assert response.status_code == 409
            assert response.json()["error"]["code"] == "transaction_already_reviewed"
    assert (
        await scalar(
            resources, "SELECT count(*) FROM audit_logs WHERE entity_id = :id", id=uuid.UUID(tx_id)
        )
        == 1
    )
    expected = [Decimal(300), Decimal(200)] if winner == "COMPLETED" else [Decimal(500), Decimal(0)]
    assert await balances(resources, source, destination) == expected


async def test_held_funds_cannot_be_spent_even_while_the_review_runs(
    client: AsyncClient,
    resources: AppResources,
    alice: LoggedInUser,
    fraud: ScriptedFraudEvaluator,
) -> None:
    analyst = await signed_in(client, "analyst@finguard.io", Role.ANALYST, resources)
    source = await open_funded_account(client, resources, alice, "100")
    _, destination = await create_customer_account(resources, "TRY")
    tx_id = await _flag(client, alice, source, destination, fraud, "80")

    responses = await _gather(
        _review(client, analyst, tx_id, "approve"),
        *(post_transfer(client, alice, source, destination, "10") for _ in range(10)),
    )

    assert responses[0].status_code == 200
    # Only the 20 not held was ever available, before and after the approval.
    assert Counter(r.status_code for r in responses[1:]) == {201: 2, 422: 8}
    assert await balances(resources, source, destination) == [Decimal(0), Decimal(100)]


# ---------------------------------------------------------------- lock-order regression


class LockWatch:
    """Records Redis I/O and DB row-lock windows in the order they happen."""

    def __init__(self) -> None:
        self.events: list[str] = []
        self.redis_commands: list[str] = []

    def wrap(self, label: str, original: Callable[..., Awaitable[Any]]) -> Callable[..., Any]:
        async def recorded(*args: Any, **kwargs: Any) -> Any:
            self.events.append(label)
            if label == "redis" and len(args) > 1 and isinstance(args[1], str):
                self.redis_commands.append(args[1].upper())
            return await original(*args, **kwargs)

        return recorded

    def redis_calls_under_lock(self) -> list[int]:
        locked, offending = False, []
        for index, event in enumerate(self.events):
            if event == "lock":
                locked = True
            elif event == "unlock":
                locked = False
            elif event == "redis" and locked:
                offending.append(index)
        return offending


@pytest.fixture
def watch(monkeypatch: pytest.MonkeyPatch) -> LockWatch:
    watch = LockWatch()
    patches: list[tuple[type, str, str]] = [
        (Redis, "execute_command", "redis"),
        (Pipeline, "execute", "redis"),
        (AccountRepository, "get_for_update_ordered", "lock"),
        (UnitOfWork, "commit", "unlock"),
        (UnitOfWork, "rollback", "unlock"),
        (AsyncSession, "close", "unlock"),
    ]
    for owner, name, label in patches:
        monkeypatch.setattr(owner, name, watch.wrap(label, getattr(owner, name)))
    return watch


async def test_no_redis_call_happens_while_account_rows_are_locked(
    client: AsyncClient,
    resources: AppResources,
    alice: LoggedInUser,
    fraud: ScriptedFraudEvaluator,
    watch: LockWatch,
) -> None:
    analyst = await signed_in(client, "analyst@finguard.io", Role.ANALYST, resources)
    source = await open_funded_account(client, resources, alice, "1000")
    _, destination = await create_customer_account(resources, "TRY")
    watch.events.clear()

    fraud.score = None  # the real rules, including the Redis-backed location signal
    await post_transfer(client, alice, source, destination, "10", key="watched-transfer")
    await post_transfer(client, alice, source, destination, "10", key="watched-transfer")
    await post_transfer(client, alice, source, destination, "5000")  # insufficient funds
    approved = await _flag(client, alice, source, destination, fraud, "20")
    await _review(client, analyst, approved, "approve")
    rejected = await _flag(client, alice, source, destination, fraud, "20")
    await _review(client, analyst, rejected, "reject")

    assert watch.events.count("lock") >= 6
    assert watch.events.count("redis") >= 10
    # Rate limiting (EVALSHA), idempotency (SET) and location signals (pipeline) all ran.
    assert {"EVALSHA", "SET"} <= set(watch.redis_commands)
    assert watch.redis_calls_under_lock() == [], watch.events
