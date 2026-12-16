"""Opaque keyset cursors.

The cursor is base64url(JSON) so clients treat it as a token, not a page number, and the
server may change its contents later (``v`` is the format version).
"""

import base64
import binascii
import json
from typing import Final

from app.core.exceptions import InvalidCursorError

_VERSION: Final = 1


def encode_cursor(entry_seq: int) -> str:
    raw = json.dumps({"v": _VERSION, "seq": entry_seq}, separators=(",", ":")).encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def decode_cursor(cursor: str) -> int:
    """Return the entry_seq to continue *before*. Raises InvalidCursorError."""
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        payload = json.loads(base64.urlsafe_b64decode(padded.encode()))
    except (binascii.Error, UnicodeDecodeError, ValueError) as exc:
        raise InvalidCursorError from exc
    if not isinstance(payload, dict) or payload.get("v") != _VERSION:
        raise InvalidCursorError
    seq = payload.get("seq")
    if not isinstance(seq, int) or isinstance(seq, bool) or seq < 1:
        raise InvalidCursorError
    return seq
