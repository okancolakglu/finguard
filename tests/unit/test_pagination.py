import base64

import pytest

from app.core.exceptions import InvalidCursorError
from app.schemas.pagination import decode_cursor, encode_cursor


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
