# 0004. Two-layer idempotency

- Status: Accepted; refined by [0013](0013-idempotency-design.md) (implementation details)
- Date: 2026-12-16

## Context
Clients retry on timeouts. A retried transfer must never move money twice, and a retry
must return the same answer the first attempt produced.

## Decision
Clients send an `Idempotency-Key` header on mutating payment requests.

1. **Redis (fast path).** `SET NX` an in-flight lock with a **short TTL** (seconds), so a
   crashed worker cannot block a key for long. The completed response (status code + body)
   is cached under a separate key with a 24h TTL.
2. **PostgreSQL (correctness).** An idempotency record with
   `UNIQUE (initiated_by, idempotency_key)`, a hash of the request payload, a status and the
   stored response, written in the same transaction as the business effect. If Redis is
   flushed, the unique constraint still prevents a duplicate effect.

Outcomes for a repeated key:
- different payload (`request_hash` mismatch) -> **422**
- original still in flight -> **409**
- original completed -> replay the stored status and body with `Idempotent-Replayed: true`

## Consequences
- Redis loss degrades latency, never correctness.
- Every idempotent endpoint must persist its response; payload hashing must be canonical.
