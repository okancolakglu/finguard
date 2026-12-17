# 0020. Sliding-window rate limiting in Redis, before idempotency

- Status: Accepted
- Date: 2026-12-17

## Context
Without rate limits, a single client can brute-force passwords, enumerate accounts,
or flood the transfer endpoint and exhaust database connections and row locks. Limits
must be atomic across API replicas, cheap per request and must never make a payment
incorrect.

## Decision
- **Algorithm: sliding window log** on a Redis sorted set, as one Lua script
  (`app/infra/lua/sliding_window.lua`): drop entries older than the window, count,
  add the request only if under the limit, refresh the TTL. Running it as one script
  makes check-and-add atomic, so concurrent requests can never exceed the limit.
  The caller passes the current time, which keeps windows testable with an injected
  clock.
- **Policies** (all settings): `API` per user on every authenticated route, `TRANSFER`
  per user on `POST /transfers`, `AUTH` per client IP on `/auth/*`, `LOGIN` per client
  IP on `POST /auth/login`. A route-specific policy applies on top of its router's
  policy.
- **Placement:** FastAPI dependencies, after authentication and before the endpoint.
  A 429 therefore never reaches the service layer: no Idempotency-Key is consumed, no
  database transaction starts, no row lock is taken. Per-user limits need the
  authenticated identity, which is why this is a dependency and not a middleware.
- **Responses:** 429 with the standard error envelope, `Retry-After`, and
  `X-RateLimit-Limit` / `-Remaining` / `-Reset` (seconds until the next slot frees up)
  on every limited route.
- **Fail-open:** if Redis is unavailable, the request passes and a warning is logged.
  Rate limiting protects capacity; it is not a correctness mechanism.

## Consequences
- A sliding log is exact but stores one entry per accepted request. At the configured
  limits (tens per minute) that is negligible; at very high limits a sliding-window
  counter (two fixed buckets) would use constant memory.
- The window uses the API instance's clock; replicas need synchronized clocks (NTP).
- During a Redis outage there is no rate limiting. Login brute force is still slowed
  by argon2, and the outage is visible in logs and metrics.
- Per-IP limits share one budget behind a NAT. That is why authenticated routes are
  limited per user.
