# 0013. Idempotency design: Redis fast path, database guarantee

- Status: Accepted
- Date: 2026-12-17
- Refines: [0004](0004-two-layer-idempotency.md)

## Context
Clients retry when a response is lost to a timeout, a crash or a flaky network. A retried
transfer must never move money twice, and the client must get the same answer it would
have received the first time. Duplicates also arrive *concurrently*, for example from a
double-click or an over-eager retry policy. Redis is fast but can be flushed, evicted,
restarted or unreachable, and it shares no transaction with Postgres.

## Decision
- Every `POST /transfers` needs an `Idempotency-Key` header: 8–255 visible ASCII
  characters, scoped per user. `request_hash` is the SHA-256 of the canonical JSON of the
  business payload (accounts, amount normalised to 4 decimals, description). Client
  context headers are left out of the hash: a retry from another network is still the
  same request.
- **Redis fast path** (`idem:{user_id}:{key}`):
  - `SET … NX GET EX 60` stores `IN_PROGRESS` and reads any existing record in one atomic
    command (Redis 7). No Lua script is needed for this step.
  - A concurrent duplicate gets 409 with `Retry-After`.
  - A completed record (TTL 24 h) is replayed with `Idempotent-Replayed: true`.
  - A different `request_hash` gets 422.
  - A failure that changed nothing releases the lock with a compare-and-delete Lua
    script, so the key can be retried. The script never deletes a lock that expired and
    was taken over by another request.
- **Database guarantee**:
  - `UNIQUE(initiated_by, idempotency_key)` on `transactions`.
  - The service looks the key up before locking and again after locking. The second
    lookup catches a duplicate that queued behind the winner's row locks.
  - A unique violation on INSERT is handled by rolling back and replaying the winner's
    row. This covers a duplicate that got past every other check.
- **The response is stored on the transaction row** (`response_status`, `response_body`)
  rather than in a separate `idempotency_records` table:
  - Every idempotent request creates exactly one transaction row, so key, payload hash
    and response are written by the same INSERT in the same commit. A crash can never
    leave "money moved but no stored response", or the reverse.
  - No second table or join is needed, and the unique constraint protects the response
    too.
  - `response_body` is `json`, not `jsonb`, because `jsonb` reorders keys. A database
    replay is therefore byte-for-byte the first response.
  - The stored body is the **original** answer. A FLAGGED transfer that an analyst later
    approves still replays as FLAGGED. `GET /transfers/{id}` shows the current state.
- Validation failures (insufficient funds, frozen account, …) store nothing and free the
  key. They had no side effects, so retrying is safe and even desirable, for example
  after a top-up.
- **Redis is optional at runtime**:
  - Any `RedisError` is logged as a warning and the request continues on the database
    path.
  - The client fails fast: 1 s socket timeouts and one immediate retry instead of
    redis-py's default backoff.
- **No row lock is held across a network call**. On replay and on error the transaction
  is rolled back before Redis is contacted.
- Admin deposits stay non-idempotent for now (ADR-0010). The same mechanism can be
  applied to them later; it needs the transaction row, which they already create.

## Consequences
- Correctness depends only on Postgres. Tests prove this with Redis flushed, with Redis
  unreachable, and with a duplicate that reaches the unique index.
- Without Redis, concurrent duplicates queue on row locks instead of getting a quick 409.
  The result stays correct; the cost is latency.
- Idempotency keys are not expired in the database. A retention job could
  archive old rows; the replay window then becomes "as long as the row exists".
- A circuit breaker could avoid even the 1 s timeout per request during a Redis outage.
