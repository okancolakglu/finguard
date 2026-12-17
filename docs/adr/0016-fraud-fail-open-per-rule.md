# 0016. Fraud rules fail open, one rule at a time

- Status: Accepted
- Date: 2026-12-17

## Context
A fraud rule can fail: a bug, an unexpected value, a database query error, a Redis
outage behind its signal. The question is what such a failure does to the payment.
Failing closed (reject or 500 every transfer) turns a fraud-tooling bug into a full
payment outage. Failing open for the whole engine would silently disable all fraud
checks.

## Decision
- **Per-rule fail-open.** `FraudEngine` catches any exception from a rule, logs
  `fraud_rule_failed` with the rule code and exception type, and records the rule as not
  triggered with `details.rule_error`. The other rules still score the transfer.
- **Database reads in a SAVEPOINT.** In PostgreSQL a failed statement aborts the whole
  transaction. Each rule query therefore runs in `begin_nested()`. A failure rolls back
  only to the savepoint, and the transfer's transaction stays usable.
- **Redis-backed signals degrade explicitly.** If the location window can't be read,
  the signal is marked unavailable (`redis_unavailable`). `MULTI_LOCATION` then reports
  it as skipped, and a warning is logged. The Redis client keeps its 1 s timeout and a
  single retry, so the extra latency is bounded.
- Every skip is visible: in the stored `fraud_evaluation`, in the logs, and in the alert
  details an analyst sees.

## Consequences
- During a partial outage, fraud detection is weaker but payments keep working. This is
  the explicit trade-off: availability over completeness for one signal, never for the
  money invariants (those are database constraints).
- An attacker who can break one rule (for example by taking Redis down) removes only
  that rule's weight. The remaining rules still flag and reject.
- In production, `rule_error` rates need monitoring and alerting. A rule that is
  silently always skipped is a detection gap.
