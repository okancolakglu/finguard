# 0024. Background jobs in a separate worker service with advisory locks

- Status: Accepted
- Date: 2026-12-17

## Context
Two tasks must run periodically, independently of requests: releasing holds that
nobody reviewed in time, and reconciling the ledger. They could run as an asyncio task
inside every API process or as a separate process.

## Decision
- **Separate compose service** (`worker`) running the same image with
  `python -m app.worker`. Reasons: API replicas scale with traffic, while jobs need
  exactly one active runner; a long reconciliation does not compete with request
  latency or the API's connection pool; the worker gets its own statement timeout
  (`WORKER_STATEMENT_TIMEOUT_MS`) without loosening the API's.
- **Testable jobs:** each job exposes `run_once(now)`; tests pass any time.
- **Safe with replicas:** each run takes `pg_try_advisory_lock(<job key>)` on a
  dedicated connection. If another replica holds it, the run is skipped (counted as
  `skipped`). The lock is session-level, so PostgreSQL releases it if the worker dies.
- **Correct even without that lock:** hold expiry handles each transfer in its own
  transaction, with the same lock order as an analyst review (accounts by id, then the
  transaction row), and re-checks that the transfer is still FLAGGED under the lock.
  An approval racing the job, or two jobs, can never settle a transfer twice.
- **Hold expiry:** `release_held_transaction`, status REJECTED with reason
  `HOLD_EXPIRED`, alerts EXPIRED (closed without a reviewer, a new additive enum
  value), audit entry with `actor_id = NULL` and `meta.actor = "system"`. Four-eyes
  applies to people, not to the system.
- **Reconciliation:** `verify_all()`, exported as the `finguard_ledger_discrepancies`
  gauge, one structured error log per discrepancy. It never fixes anything: a
  discrepancy means a bug or tampering and needs a human.
- **Observability:** `finguard_job_runs_total{job,result}`, plus `/metrics` (same token
  as the API) and `/health/live` on `WORKER_METRICS_PORT`, reachable only inside the
  compose network.

## Consequences
- One more process to deploy and monitor; its health check covers liveness only.
- Jobs run on intervals, not at exact times: a hold expires up to one interval
  (default 60 s) after its deadline.
- The expiry batch (`HOLD_EXPIRY_BATCH_SIZE`) bounds each run; a backlog drains over
  several runs.
