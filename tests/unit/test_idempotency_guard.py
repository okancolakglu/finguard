import json
import uuid
from decimal import Decimal
from ipaddress import ip_address

import pytest
from redis.exceptions import ConnectionError as RedisConnectionError

from app.core.config import Settings
from app.core.exceptions import IdempotencyKeyInUseError, IdempotencyKeyReusedError
from app.services.idempotency import (
    IdempotencyGuard,
    Lease,
    StoredResponse,
    redis_key,
    request_fingerprint,
)
from app.services.transfers import ClientContext, TransferCommand

USER = uuid.UUID("00000000-0000-4000-8000-000000000001")
KEY = "client-key-0001"


class FakeStore:
    """In-memory IdempotencyStore; ``down=True`` simulates an unreachable Redis."""

    def __init__(self, *, down: bool = False) -> None:
        self.data: dict[str, str] = {}
        self.ttls: dict[str, int] = {}
        self.down = down

    def _check(self) -> None:
        if self.down:
            raise RedisConnectionError("redis is down")

    async def put_if_absent(self, key: str, value: str, ttl_seconds: int) -> str | None:
        self._check()
        if key in self.data:
            return self.data[key]
        self.data[key], self.ttls[key] = value, ttl_seconds
        return None

    async def put(self, key: str, value: str, ttl_seconds: int) -> None:
        self._check()
        self.data[key], self.ttls[key] = value, ttl_seconds

    async def delete_if_equals(self, key: str, expected: str) -> bool:
        self._check()
        if self.data.get(key) != expected:
            return False
        del self.data[key]
        return True


@pytest.fixture
def store() -> FakeStore:
    return FakeStore()


@pytest.fixture
def guard(store: FakeStore, settings: Settings) -> IdempotencyGuard:
    return IdempotencyGuard(store, settings)


async def _lease(guard: IdempotencyGuard, request_hash: str = "h1") -> Lease:
    lease = await guard.begin(USER, KEY, request_hash)
    assert isinstance(lease, Lease)
    return lease


async def test_first_request_acquires_a_short_lived_lock(
    guard: IdempotencyGuard, store: FakeStore, settings: Settings
) -> None:
    lease = await _lease(guard)

    assert lease.redis_key == f"idem:{USER}:{KEY}"
    assert lease.lock_value is not None
    assert json.loads(store.data[lease.redis_key])["state"] == "IN_PROGRESS"
    assert store.ttls[lease.redis_key] == settings.idempotency_lock_ttl_seconds


async def test_concurrent_duplicate_is_told_to_retry_later(
    guard: IdempotencyGuard, settings: Settings
) -> None:
    await _lease(guard)

    with pytest.raises(IdempotencyKeyInUseError) as caught:
        await guard.begin(USER, KEY, "h1")

    assert caught.value.retry_after_seconds == settings.idempotency_retry_after_seconds


@pytest.mark.parametrize("complete_first", [False, True])
async def test_different_payload_is_rejected_in_flight_and_after_completion(
    guard: IdempotencyGuard, *, complete_first: bool
) -> None:
    lease = await _lease(guard)
    if complete_first:
        await guard.complete(lease, StoredResponse(201, {"id": "x"}))

    with pytest.raises(IdempotencyKeyReusedError):
        await guard.begin(USER, KEY, "other-hash")


async def test_completed_request_is_replayed_with_its_original_response(
    guard: IdempotencyGuard, store: FakeStore, settings: Settings
) -> None:
    lease = await _lease(guard)
    response = StoredResponse(201, {"id": "t-1", "amount": "10.0000"})

    await guard.complete(lease, response)

    assert await guard.begin(USER, KEY, "h1") == response
    assert store.ttls[lease.redis_key] == settings.idempotency_response_ttl_seconds


async def test_abandon_frees_the_key(guard: IdempotencyGuard) -> None:
    lease = await _lease(guard)

    await guard.abandon(lease)

    assert isinstance(await guard.begin(USER, KEY, "h1"), Lease)


async def test_abandon_never_deletes_a_lock_taken_over_by_another_request(
    guard: IdempotencyGuard, store: FakeStore
) -> None:
    stale = await _lease(guard)
    store.data.clear()  # our lock expired ...
    fresh = await _lease(guard)  # ... and another request took the key

    await guard.abandon(stale)

    assert store.data[fresh.redis_key] == fresh.lock_value


async def test_unavailable_redis_degrades_to_the_database_path(settings: Settings) -> None:
    guard = IdempotencyGuard(FakeStore(down=True), settings)

    lease = await guard.begin(USER, KEY, "h1")

    assert lease == Lease(redis_key(USER, KEY), "h1", lock_value=None)
    # Neither call may raise: the database already holds the truth.
    await guard.complete(lease, StoredResponse(201, {}))
    await guard.abandon(lease)


async def test_failures_after_acquiring_are_swallowed(
    guard: IdempotencyGuard, store: FakeStore
) -> None:
    lease = await _lease(guard)
    store.down = True

    await guard.complete(lease, StoredResponse(201, {}))
    await guard.abandon(lease)


def test_fingerprint_is_independent_of_key_order() -> None:
    assert request_fingerprint({"a": "1", "b": None}) == request_fingerprint({"b": None, "a": "1"})
    assert request_fingerprint({"a": "1"}) != request_fingerprint({"a": "2"})
    assert len(request_fingerprint({})) == 64


def _command(amount: str, **overrides: object) -> TransferCommand:
    values: dict[str, object] = {
        "idempotency_key": KEY,
        "source_account_id": USER,
        "destination_account_id": uuid.UUID(int=2),
        "amount": Decimal(amount),
        "description": "rent",
        **overrides,
    }
    return TransferCommand(**values)  # type: ignore[arg-type]


def test_transfer_fingerprint_normalises_amount_and_ignores_client_context() -> None:
    context = ClientContext("TR", ip_address("10.0.0.1"), "device-1")

    assert _command("10").fingerprint() == _command("10.0000").fingerprint()
    assert _command("10").fingerprint() == _command("10", context=context).fingerprint()
    assert _command("10").fingerprint() != _command("10.0001").fingerprint()
    assert _command("10").fingerprint() != _command("10", description=None).fingerprint()
