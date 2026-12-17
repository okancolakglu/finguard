"""Opaque keyset cursors.

The cursor is base64url(JSON) so clients treat it as a token, not a page number, and the
server may change its contents later (``v`` is the format version).
"""

import base64
import binascii
import json
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Final

from app.core.exceptions import InvalidCursorError

_VERSION: Final = 1


@dataclass(frozen=True, slots=True)
class TimeKey:
    """Position in a (created_at DESC, id DESC) listing: continue strictly after it."""

    created_at: datetime
    id: uuid.UUID


def _encode(payload: dict[str, Any]) -> str:
    raw = json.dumps({"v": _VERSION, **payload}, separators=(",", ":")).encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def _decode(cursor: str) -> dict[str, Any]:
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        payload = json.loads(base64.urlsafe_b64decode(padded.encode()))
    except (binascii.Error, UnicodeDecodeError, ValueError) as exc:
        raise InvalidCursorError from exc
    if not isinstance(payload, dict) or payload.get("v") != _VERSION:
        raise InvalidCursorError
    return payload


def encode_cursor(entry_seq: int) -> str:
    return _encode({"seq": entry_seq})


def decode_cursor(cursor: str) -> int:
    """Return the entry_seq to continue *before*. Raises InvalidCursorError."""
    seq = _decode(cursor).get("seq")
    if not isinstance(seq, int) or isinstance(seq, bool) or seq < 1:
        raise InvalidCursorError
    return seq


def encode_time_cursor(key: TimeKey) -> str:
    return _encode({"ts": key.created_at.isoformat(), "id": str(key.id)})


def decode_time_cursor(cursor: str) -> TimeKey:
    payload = _decode(cursor)
    timestamp, key_id = payload.get("ts"), payload.get("id")
    if not isinstance(timestamp, str) or not isinstance(key_id, str):
        raise InvalidCursorError
    try:
        created_at = datetime.fromisoformat(timestamp)
        parsed_id = uuid.UUID(key_id)
    except ValueError as exc:
        raise InvalidCursorError from exc
    if created_at.tzinfo is None:
        raise InvalidCursorError
    return TimeKey(created_at, parsed_id)
