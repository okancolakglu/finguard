# Architecture Decision Records

Short records of significant decisions: context, decision, consequences.
New ADRs are appended with the next number; superseded ones are marked, never deleted.

| #    | Title                                                      | Status   |
|------|------------------------------------------------------------|----------|
| 0001 | [Layered architecture](0001-layered-architecture.md)       | Accepted |
| 0002 | [Money representation](0002-money-representation.md)       | Accepted |
| 0003 | [Double-entry ledger and fund holds](0003-double-entry-ledger-and-holds.md) | Superseded in part (0010, 0011) |
| 0004 | [Two-layer idempotency](0004-two-layer-idempotency.md)     | Accepted, refined by 0013 |
| 0005 | [Error model](0005-error-model.md)                         | Accepted |
| 0006 | [Real infrastructure in integration tests](0006-real-infrastructure-in-tests.md) | Accepted |
| 0007 | [Authentication tokens](0007-authentication-tokens.md)     | Accepted |
| 0008 | [Authorization (RBAC)](0008-authorization-rbac.md)         | Accepted |
| 0009 | [Unit of work and transaction boundaries](0009-unit-of-work.md) | Accepted |
| 0010 | [Ledger as the source of truth](0010-ledger-as-source-of-truth.md) | Accepted |
| 0011 | [Treasury (system) accounts](0011-treasury-system-accounts.md) | Accepted |
| 0012 | [Append-only enforcement in the database](0012-append-only-enforcement.md) | Accepted |
| 0013 | [Idempotency design: Redis fast path, database guarantee](0013-idempotency-design.md) | Accepted |
| 0014 | [Pessimistic locking with ordered locks](0014-pessimistic-ordered-locking.md) | Accepted |
| 0015 | [Fraud scoring as a rule engine](0015-fraud-rule-engine.md) | Accepted |
| 0016 | [Fraud rules fail open, one rule at a time](0016-fraud-fail-open-per-rule.md) | Accepted |
| 0017 | [Collect fraud signals before taking row locks](0017-fraud-signals-before-locks.md) | Accepted |
| 0018 | [Hold and review for suspicious transfers](0018-hold-and-review.md) | Accepted |
| 0019 | [Four-eyes principle for fraud reviews](0019-four-eyes-review.md) | Accepted |
| 0020 | [Sliding-window rate limiting before idempotency](0020-rate-limiting.md) | Accepted |
| 0021 | [HTTP hardening, trusted proxies and login lockout](0021-http-hardening-and-login-lockout.md) | Accepted |
| 0022 | [Prometheus metrics behind a static bearer token](0022-metrics-endpoint-protection.md) | Accepted |
| 0023 | [Database timeouts answer 503; readiness checks the schema version](0023-database-timeouts-and-readiness.md) | Accepted |
| 0024 | [Background jobs in a separate worker with advisory locks](0024-background-worker.md) | Accepted |
| 0025 | [Web console: a same-origin SPA behind the trusted proxy](0025-web-console-architecture.md) | Accepted |
| 0026 | [Browser token storage: access token in memory, refresh token in sessionStorage](0026-browser-token-storage.md) | Accepted |
