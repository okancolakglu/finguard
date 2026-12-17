import base64
import uuid
from datetime import UTC, datetime

import pytest

from app.core.exceptions import InvalidCursorError
from app.schemas.pagination import (
    TimeKey,
    decode_cursor,
    decode_time_cursor,
    encode_cursor,
    encode_time_cursor,
)


def _b64(raw: str) -> str:
    return base64.urlsafe_b64encode(raw.encode()).decode().rstrip("=")


@pytest.mark.parametrize("seq", [1, 50, 2**40])
def test_cursor_roundtrip(seq: int) -> None:
    cursor = encode_cursor(seq)

    assert decode_cursor(cursor) == seq
    assert "=" not in cursor  # URL-safe without padding


@pytest.mark.parametrize(
    "cursor",
    [
        "not-base64!!",
        _b64("not json"),
        _b64("[1, 2]"),
        _b64('{"seq": 5}'),  # missing version
        _b64('{"v": 2, "seq": 5}'),  # unknown version
        _b64('{"v": 1, "seq": 0}'),
        _b64('{"v": 1, "seq": -3}'),
        _b64('{"v": 1, "seq": "5"}'),
        _b64('{"v": 1, "seq": true}'),
    ],
)
def test_tampered_cursors_are_rejected(cursor: str) -> None:
    with pytest.raises(InvalidCursorError):
        decode_cursor(cursor)


def test_time_cursor_roundtrip() -> None:
    key = TimeKey(datetime(2026, 12, 17, 9, 30, 1, 123456, tzinfo=UTC), uuid.uuid4())

    assert decode_time_cursor(encode_time_cursor(key)) == key


@pytest.mark.parametrize(
    "cursor",
    [
        _b64('{"v": 1, "seq": 5}'),
        _b64('{"v": 1, "ts": "2026-12-17T09:30:00+00:00"}'),
        _b64('{"v": 1, "ts": 5, "id": "x"}'),
        _b64('{"v": 1, "ts": "yesterday", "id": "00000000-0000-0000-0000-000000000001"}'),
        _b64('{"v": 1, "ts": "2026-12-17T09:30:00+00:00", "id": "not-a-uuid"}'),
        _b64('{"v": 1, "ts": "2026-12-17T09:30:00", "id": "00000000-0000-0000-0000-000000000001"}'),
    ],
)
def test_invalid_time_cursors_are_rejected(cursor: str) -> None:
    with pytest.raises(InvalidCursorError):
        decode_time_cursor(cursor)
