"""List endpoints run a fixed number of SQL statements per page (no N+1)."""

import uuid
from collections.abc import Iterator
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import event
from sqlalchemy.engine import Engine

from app.core.resources import AppResources
from app.models.enums import Role
from tests.integration.conftest import ScriptedFraudEvaluator
from tests.integration.helpers import (
    LoggedInUser,
    create_customer_account,
    open_funded_account,
    post_transfer,
    signed_in,
)


class StatementCounter:
    def __init__(self) -> None:
        self.count = 0

    def __call__(self, *args: Any) -> None:
        del args
        self.count += 1


@pytest.fixture
def statements() -> Iterator[StatementCounter]:
    counter = StatementCounter()
    event.listen(Engine, "before_cursor_execute", counter)
    yield counter
    event.remove(Engine, "before_cursor_execute", counter)


async def _count(
    client: AsyncClient, statements: StatementCounter, path: str, user: LoggedInUser
) -> tuple[int, int]:
    before = statements.count
    response = await client.get(path, headers=user.headers)
    assert response.status_code == 200, response.text
    return statements.count - before, len(response.json()["items"])


async def _transfers(
    client: AsyncClient,
    alice: LoggedInUser,
    accounts: tuple[uuid.UUID, uuid.UUID],
    fraud: ScriptedFraudEvaluator,
    count: int,
) -> None:
    fraud.score = 50  # FLAGGED: every transfer also creates an alert
    for _ in range(count):
        await post_transfer(client, alice, *accounts, "1")
    fraud.score = 0


@pytest.mark.parametrize(
    ("path", "staff"),
    [
        ("/api/v1/transfers?limit=50", False),
        ("/api/v1/fraud/alerts?limit=50", True),
        ("/api/v1/fraud/alerts?review_status=OPEN&limit=50", True),
    ],
)
async def test_list_endpoints_do_not_query_per_item(
    client: AsyncClient,
    resources: AppResources,
    fraud: ScriptedFraudEvaluator,
    statements: StatementCounter,
    path: str,
    staff: bool,
) -> None:
    alice = await signed_in(client, "alice@finguard.io")
    reader = (
        await signed_in(client, "analyst@finguard.io", Role.ANALYST, resources) if staff else alice
    )
    source = await open_funded_account(client, resources, alice, "1000")
    _, destination = await create_customer_account(resources, "TRY")

    await _transfers(client, alice, (source, destination), fraud, 2)
    small = await _count(client, statements, path, reader)
    await _transfers(client, alice, (source, destination), fraud, 18)
    large = await _count(client, statements, path, reader)

    assert (small[1], large[1]) == (2, 20)
    assert small[0] == large[0]  # same statements for 2 and 20 items


async def test_ledger_page_does_not_query_per_entry(
    client: AsyncClient,
    resources: AppResources,
    fraud: ScriptedFraudEvaluator,
    statements: StatementCounter,
) -> None:
    alice = await signed_in(client, "alice@finguard.io")
    source = await open_funded_account(client, resources, alice, "1000")
    _, destination = await create_customer_account(resources, "TRY")
    path = f"/api/v1/accounts/{source}/ledger?limit=50"

    small = await _count(client, statements, path, alice)
    for _ in range(10):
        await post_transfer(client, alice, source, destination, "1")
    large = await _count(client, statements, path, alice)

    del fraud
    assert (small[1], large[1]) == (1, 11)
    assert small[0] == large[0]
