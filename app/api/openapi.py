"""Metadata for the OpenAPI document served at /docs and /openapi.json."""

from typing import Any, Final

API_VERSION: Final = "1.0.0"

DESCRIPTION: Final = """
Payment processing with real-time fraud detection.

**Authentication.** `POST /api/v1/auth/login` returns a short-lived access token and a
rotating refresh token. Send the access token as `Authorization: Bearer <token>`.
Every refresh returns a new refresh token; presenting an already used one revokes
the whole token family.

**Errors.** Every error uses one envelope:
`{"error": {"code": "...", "message": "...", "request_id": "..."}}`. `code` is stable
and meant for programs; `message` is for people. `request_id` equals the
`X-Request-ID` response header and identifies the request in the server logs.

**Money.** Amounts are decimal strings with up to 4 fractional digits (`"125.50"`),
never floating-point numbers.

**Rate limits.** Rate-limited responses carry `X-RateLimit-Limit`, `X-RateLimit-Remaining`
and `X-RateLimit-Reset`. Over the limit the API answers `429` with `Retry-After`.
Request bodies over the configured limit (64 KiB by default) are rejected with `413`.

**Retries.** `503` (database busy) and `409 idempotency_key_in_use` carry
`Retry-After`. Retrying a transfer with the same `Idempotency-Key` never moves
money twice.
""".strip()

TAGS: Final[list[dict[str, Any]]] = [
    {
        "name": "auth",
        "description": "Registration, login, refresh-token rotation and logout. "
        "Rate limited per client IP; repeated failed logins lock out the email and IP pair.",
    },
    {"name": "users", "description": "The current user; role changes (ADMIN)."},
    {
        "name": "accounts",
        "description": "Single-currency accounts and their append-only, double-entry ledger. "
        "`available = balance - held_amount`.",
    },
    {
        "name": "transfers",
        "description": "Idempotent transfers between accounts of the same currency. Each "
        "transfer is scored by the fraud engine: COMPLETED (score < 40), FLAGGED (funds "
        "held until an analyst decides) or REJECTED (score >= 80, nothing moves).",
    },
    {
        "name": "fraud",
        "description": "Alert triage and the review of FLAGGED transfers (ANALYST, ADMIN). "
        "A reviewer cannot review their own transfer.",
    },
    {
        "name": "admin",
        "description": "Back office (ADMIN): account status, simulated deposits from the "
        "treasury, ledger reconciliation.",
    },
    {"name": "health", "description": "Liveness and readiness probes for orchestrators."},
]
