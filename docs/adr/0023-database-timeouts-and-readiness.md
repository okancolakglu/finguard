# 0023. Database timeouts answer 503; readiness includes the schema version

- Status: Accepted
- Date: 2026-12-17

## Context
Transfers lock rows with `SELECT … FOR UPDATE`. Without a bound, a request queued
behind a long transaction (or a stuck one) waits indefinitely while it holds a pooled
connection, and the pool drains under contention. A slow query does the same.
Separately, an API replica started against a database that has not been migrated yet
would fail at random points instead of not receiving traffic.

## Decision
- Every API connection sets `statement_timeout` (`DB_STATEMENT_TIMEOUT_MS`, default 5 s)
  and `lock_timeout` (`DB_LOCK_TIMEOUT_MS`, default 3 s) as server settings. Migrations
  use their own engine without these limits.
- SQLSTATE `55P03` (lock timeout) maps to **503 `lock_timeout`**, `57014` (statement
  timeout) to **503 `statement_timeout`**, both with `Retry-After`
  (`DB_BUSY_RETRY_AFTER_SECONDS`). Not 409: nothing conflicts with the resource's state;
  it is transient contention, and the same request is expected to succeed later.
- The transfer service already rolls back and releases the Idempotency-Key on any
  failure, so the client retries with the **same key** and the transfer is processed
  exactly once.
- Any other database error stays a 500 without driver details.
- Pool size, overflow, checkout timeout and recycle interval come from settings.
- `/health/ready` also compares `alembic_version` with the migration head shipped in
  the image and reports `migrations: down` (503) if they differ.
- Graceful shutdown: uvicorn drains in-flight requests for up to 20 s
  (`--timeout-graceful-shutdown`, compose `stop_grace_period: 30s`); the lifespan then
  closes Redis and disposes the engine.

## Consequences
- Under heavy contention on one account, some requests get 503 instead of waiting.
  That is visible in the HTTP metrics (status label) and in the lock-wait histogram.
- The timeouts must stay above the slowest legitimate query (reconciliation runs in
  the worker, on its own connections and settings).
- During a rolling deploy with a new migration, old replicas report not-ready once the
  schema moves ahead. Expand/contract migrations keep old code working; the readiness
  check makes a missed migration obvious instead of silent.
