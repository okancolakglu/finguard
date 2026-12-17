# FinGuard

[![CI](https://github.com/okancolakglu/finguard/actions/workflows/ci.yml/badge.svg)](https://github.com/okancolakglu/finguard/actions/workflows/ci.yml)
[![Coverage](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/okancolakglu/finguard/badges/coverage-badge.json)](https://github.com/okancolakglu/finguard/actions/workflows/ci.yml)
![Python 3.12](https://img.shields.io/badge/python-3.12-blue)
![mypy strict](https://img.shields.io/badge/mypy-strict-blue)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

A payment-processing REST API with real-time fraud detection: idempotent transfers on a
double-entry ledger, a rule-based fraud engine with held funds and analyst review, and
the operational pieces a payment service needs (rate limiting, metrics, timeouts,
background jobs).

**Stack:** Python 3.12 · FastAPI (async) · PostgreSQL 16 (SQLAlchemy 2.0 + asyncpg,
Alembic) · Redis 7 · Docker Compose · pytest · uv · ruff · mypy --strict · k6

## Features

- **Double-entry ledger.** Every settled money movement writes one DEBIT and one CREDIT
  entry to an append-only ledger (a trigger rejects UPDATE and DELETE). Balances are a
  cache of the ledger; reconciliation proves `SUM(credits) - SUM(debits) == balance` for
  every account. Money is `NUMERIC(19,4)` / `Decimal`, never a float.
- **Idempotent transfers.** An `Idempotency-Key` is required. Redis (`SET NX` lock plus
  a cached response) is the fast path; a `UNIQUE (initiated_by, idempotency_key)`
  constraint is the guarantee, so a retry never moves money twice, even after Redis
  loses its data. Replays return the original response with `Idempotent-Replayed: true`.
- **Concurrency safety.** Both accounts are locked with `SELECT … FOR UPDATE`, always
  in ascending id order, so opposite transfers cannot deadlock. Lock waits and
  statements are bounded and answer `503` with `Retry-After`.
- **Real-time fraud scoring.** Four configurable rules (velocity, multiple locations,
  amount anomaly with running Welford statistics, large payment to a new recipient)
  score each transfer: COMPLETED, FLAGGED (funds held) or REJECTED. Rules fail open
  one at a time, and no network call happens while account rows are locked.
- **Hold and review.** Analysts approve or reject FLAGGED transfers under the four-eyes
  principle; races between reviewers decide exactly once. A worker releases holds that
  nobody reviewed within 24 hours.
- **Authentication and authorization.** Short-lived JWT access tokens and rotating
  refresh tokens (stored as SHA-256 hashes) with reuse detection that revokes the
  whole token family. argon2id passwords with a NIST-style policy. RBAC with USER,
  ANALYST and ADMIN; other users' resources answer 404, not 403.
- **Abuse protection.** Sliding-window rate limits in an atomic Redis Lua script (per
  user, per IP for auth routes, stricter for transfers and login) with `429` and
  `Retry-After`; login lockout per email and IP; body-size limit; security headers;
  trusted-proxy handling of `X-Forwarded-For`.
- **Observability.** JSON logs with request id, user id and transaction id, with secrets
  redacted; Prometheus metrics for HTTP traffic, transfers, fraud decisions, rule hits,
  replays, rate-limit rejections, lock waits and jobs; liveness and readiness probes
  (readiness also checks that the schema is at the latest migration).
- **Background worker.** Hold expiry and periodic reconciliation run in a separate
  process. PostgreSQL advisory locks keep replicas from running the same job twice.
- **Tested against real infrastructure.** Integration tests run against PostgreSQL and
  Redis, including concurrency tests with dozens of simultaneous requests, Redis
  outages and a regression test that fails if Redis is called while rows are locked.

## Quick start

Requires Docker, and `make` (or any POSIX `sh`, such as Git Bash; on Windows, PowerShell
also works, see the table below).

```bash
cp .env.example .env                  # local defaults; change the secrets for anything shared
docker compose up --build -d --wait   # Postgres, Redis, migrations, API and worker
make demo                             # scripted walkthrough of the main flows
```

`make demo` (equivalent: `sh scripts/demo.sh`, or `scripts/demo.ps1` on Windows without
`sh`) creates a throwaway admin and runs [`scripts/demo.py`](scripts/demo.py) in a
container next to the API. It shows a
completed transfer, an idempotent replay and a reused key, a FLAGGED transfer approved
and another rejected by an analyst, the transfer rate limit, and a healthy ledger
reconciliation:

```text
3. A FLAGGED transfer, approved by an analyst
   OK Alice -> Carol 6000.00 (new recipient, large amount): FLAGGED
   Alice: balance 19850.0000, held 6000.0000, available 13850.0000
   Erin sees the OPEN alert; rules that fired: NEW_RECIPIENT_LARGE_AMOUNT +40
   OK Erin approves: COMPLETED; Carol: balance 6000.0000, held 0.0000, available 6000.0000
```

Then explore:
- Interactive API docs: http://127.0.0.1:8000/docs (disabled when
  `ENVIRONMENT=production`).
- [`docs/finguard.http`](docs/finguard.http): every endpoint as a request collection for
  the VS Code REST Client.
- Create an admin for your own requests (the password is prompted for or read from
  `ADMIN_PASSWORD`, never passed as an argument):
  `docker compose run --rm api python -m app.cli create-admin --email admin@example.com`

Every `make` target is a thin wrapper; without `make`:

| `make` | Plain command |
|--------|---------------|
| `make up` | `docker compose up --build -d --wait` |
| `make migrate` | `docker compose run --rm migrate` (also runs on every `up`) |
| `make demo` | `sh scripts/demo.sh` |
| `make demo` (Windows without `sh`) | `powershell -ExecutionPolicy Bypass -File scripts/demo.ps1` |
| `make logs` | `docker compose logs -f api` |
| `make down` | `docker compose down` |
| `make loadtest` | `sh loadtest/run.sh` |
| `make explain` | `docker compose run --rm --no-deps -v "$PWD/scripts:/srv/scripts:ro" api python -m scripts.explain_queries` |

## Architecture

```mermaid
flowchart LR
    C[Client] --> MW
    subgraph API[API process]
        MW[Middleware<br/>request id, metrics, trusted proxy,<br/>security headers, body limit, CORS] --> D[Dependencies<br/>auth, RBAC, rate limit]
        D --> R[Routers]
        R --> S[Services<br/>own the transaction]
        S --> F[Fraud engine]
        S --> RP[Repositories]
    end
    RP --> PG[(PostgreSQL)]
    S -->|idempotency, signals| RD[(Redis)]
    D -->|sliding window| RD
    W[Worker<br/>hold expiry, reconciliation] --> PG
    P[Prometheus] -.->|/metrics + token| MW
```

Dependency direction: router → service → repository → model. Routers hold no SQL and
never commit; repositories know nothing about HTTP; services own the unit of work.
A transfer passes the checks in a fixed order: middleware, authentication, rate limit,
idempotency, then row locks, so a rejected request never holds a lock or an
idempotency key.

```
app/
  main.py            app factory + lifespan (engine and Redis created and closed here)
  core/              settings, logging, domain exceptions, metrics, password policy, startup checks
  api/               dependencies, error mapping, rate limiting, OpenAPI metadata, v1 routers
  middleware/        request context, metrics, trusted proxy, security headers, body limit
  services/          business logic; fraud engine and rules in services/fraud/
  repositories/      data access
  models/ schemas/   ORM models / API contract
  db/ infra/         engine and session, Redis stores and Lua scripts
  worker/            background jobs, advisory locks, job runner
alembic/             migrations
scripts/             demo and query-plan scripts
loadtest/            k6 scenarios
tests/unit           no infrastructure
tests/integration    real PostgreSQL + Redis
docs/                ADRs, performance report, request collection
```

## API

All endpoints are under `/api/v1`. Authenticate with `Authorization: Bearer <access_token>`.

| Method & path                  | Access              | Purpose                                       |
|--------------------------------|---------------------|-----------------------------------------------|
| `POST /auth/register`          | public              | Create a USER (password policy below)         |
| `POST /auth/login`             | public              | Access token (15 min) + refresh token (7 d)   |
| `POST /auth/refresh`           | refresh token       | Rotate; reusing an old token revokes the login |
| `POST /auth/logout`            | refresh token       | Revoke all tokens of this login               |
| `GET /users/me`                | any user            | Current user                                  |
| `PATCH /users/{id}/role`       | ADMIN               | Change a user's role                          |
| `POST /accounts`               | any user            | Open an account (one per currency)            |
| `GET /accounts`                | any user            | List own accounts                             |
| `GET /accounts/{id}`           | owner, ANALYST, ADMIN | Account details (404 for others)            |
| `GET /accounts/{id}/ledger`    | owner, ANALYST, ADMIN | Ledger entries, newest first; `?cursor=&limit=` (1–200) |
| `PATCH /admin/accounts/{id}/status` | ADMIN          | Freeze / unfreeze (audited)                   |
| `POST /admin/accounts/{id}/deposit` | ADMIN          | Deposit from the currency treasury (audited)  |
| `GET /admin/ledger/verify`     | ADMIN               | Integrity check; `?account_id=` for one account |
| `POST /transfers`              | any user (source owner) | Idempotent transfer; `Idempotency-Key` header required |
| `GET /transfers`               | any user            | My transfers, newest first; `?status=&cursor=&limit=` |
| `GET /transfers/{id}`          | initiator, ANALYST, ADMIN | Current state of a transfer (404 for others) |
| `GET /fraud/alerts`            | ANALYST, ADMIN      | Alert queue, newest first; `?review_status=&rule_code=&from=&to=&cursor=&limit=` |
| `GET /fraud/alerts/{id}`       | ANALYST, ADMIN      | Alert with its transfer, every rule result and sibling alerts |
| `POST /fraud/transactions/{id}/approve` | ANALYST, ADMIN (not the initiator) | Settle a FLAGGED transfer; body `{"note": "…"}` |
| `POST /fraud/transactions/{id}/reject`  | ANALYST, ADMIN (not the initiator) | Release the hold of a FLAGGED transfer; body `{"note": "…"}` |
| `GET /fraud/stats`             | ANALYST, ADMIN      | Counts by decision, rule and review status; `?from=&to=` (default: last 7 days) |

Outside `/api/v1`: `GET /metrics` (Prometheus; bearer `METRICS_TOKEN`, 404 when unset)
and the probes `GET /api/v1/health/live` and `GET /api/v1/health/ready` (Postgres, Redis
and schema version; 503 when not ready).

Conventions:
- **Errors** always use one envelope; `code` is stable, `request_id` matches the
  `X-Request-ID` header and the server logs:
  `{"error": {"code": "insufficient_funds", "message": "…", "request_id": "…"}}`
- **Money** is a string with four decimals in responses (`"125.5000"`) and must be a
  string in requests. Floats, values <= 0, more than four decimals, and amounts above
  `MAX_TRANSFER_AMOUNT` / `MAX_DEPOSIT_AMOUNT` are rejected with 422.
- **Retries:** `429` (rate limit, login lockout), `503` (database busy) and
  `409 idempotency_key_in_use` carry `Retry-After`. Rate-limited responses carry
  `X-RateLimit-Limit`, `X-RateLimit-Remaining` and `X-RateLimit-Reset`.
- **Passwords:** 12–128 characters; not on the common-password list, not a sequence,
  at least 4 distinct characters, not containing the email's local part.
- System (treasury) accounts return 404 on every user-facing endpoint.

## Data model

```mermaid
erDiagram
    users ||--o{ refresh_tokens : "has sessions"
    users ||--o{ accounts : owns
    users ||--o{ transactions : initiates
    users ||--o{ audit_logs : "acts in"
    accounts ||--o| account_stats : "fraud baseline"
    accounts ||--o{ ledger_entries : "is posted to"
    transactions ||--|{ ledger_entries : "settles as"
    transactions ||--o{ fraud_alerts : "raises"
    users ||--o{ fraud_alerts : "reviews"
    accounts ||--o{ transactions : "source / destination"

    users {
        uuid id PK
        string email UK
        string password_hash "argon2id"
        enum role "USER | ANALYST | ADMIN"
        bool is_active
    }
    refresh_tokens {
        uuid id PK
        uuid user_id FK
        uuid family_id "rotation family"
        char token_hash UK "SHA-256"
        timestamptz expires_at
        timestamptz revoked_at
        uuid replaced_by_id FK
    }
    accounts {
        uuid id PK
        uuid owner_id FK "NULL for treasury"
        char currency "ISO 4217"
        bool is_system "treasury"
        numeric balance "cache of the ledger"
        numeric held_amount
        enum status "ACTIVE | FROZEN | CLOSED"
    }
    account_stats {
        uuid account_id PK
        bigint tx_count
        numeric mean_amount "Welford"
        numeric m2 "Welford"
    }
    transactions {
        uuid id PK
        enum type
        enum status
        numeric amount
        char currency
        uuid source_account_id FK
        uuid destination_account_id FK
        uuid initiated_by FK
        string reference
        string idempotency_key "UK with initiated_by"
        char request_hash "SHA-256 of payload"
        json response_body "replayed verbatim"
        smallint fraud_score
        enum fraud_decision "engine verdict, immutable"
        jsonb fraud_evaluation "every rule result"
        inet ip_address
    }
    fraud_alerts {
        uuid id PK
        uuid transaction_id FK
        string rule_code
        smallint score
        jsonb details
        enum review_status "OPEN | CONFIRMED | DISMISSED | EXPIRED"
        uuid reviewed_by FK
        timestamptz reviewed_at
        string review_note
    }
    ledger_entries {
        uuid id PK
        uuid transaction_id FK
        uuid account_id FK
        bigint entry_seq "gap-free per account"
        enum direction "DEBIT | CREDIT"
        numeric amount
        numeric balance_after
    }
    audit_logs {
        uuid id PK
        uuid actor_id FK
        string action
        string entity
        uuid entity_id
        jsonb meta
    }
```

Invariants:
- `ledger_entries` and `audit_logs` are append-only. A database trigger rejects
  `UPDATE` and `DELETE`.
- Every transaction's entries sum to zero.
- Per account, `SUM(credits) - SUM(debits) == balance`, and the `balance_after` chain is
  continuous.
- The sum of all balances, treasury included, is zero. Treasury accounts (one per
  currency) are the counterparty for money entering the system, so their balance goes
  negative.
- `held_amount` equals the sum of the account's FLAGGED transfers awaiting review.
- Hot queries are served by indexes: keyset pages on `(…, created_at, id)` composites,
  and a partial index on FLAGGED transfers for the hold-expiry job.
- `GET /admin/ledger/verify` checks all of these.

See ADRs [0010](docs/adr/0010-ledger-as-source-of-truth.md),
[0011](docs/adr/0011-treasury-system-accounts.md) and
[0012](docs/adr/0012-append-only-enforcement.md).

## Transfer flow

```mermaid
sequenceDiagram
    autonumber
    participant C as Client
    participant API as POST /transfers
    participant R as Redis
    participant DB as PostgreSQL
    participant F as FraudEngine

    C->>API: Bearer token, Idempotency-Key, body
    API->>R: sliding-window Lua script (API + TRANSFER quotas)
    Note over API,C: over the limit → 429 + Retry-After (key untouched)
    API->>R: SET idem:{user}:{key} IN_PROGRESS NX GET EX 60
    alt key exists
        R-->>API: COMPLETED (same hash)
        API-->>C: stored response + Idempotent-Replayed: true
        Note over API,C: IN_PROGRESS → 409 + Retry-After; other hash → 422
    else lock acquired (or Redis down: warn and continue)
        API->>DB: BEGIN; look up (initiated_by, key)
        API->>R: record + read location window (first execution only)
        API->>DB: SELECT both accounts ORDER BY id FOR UPDATE (lock_timeout 3 s)
        API->>DB: look up the key again (a duplicate may have committed meanwhile)
        API->>API: ownership (404), ACTIVE, currency, available balance
        API->>F: evaluate(context): rules use pre-collected signals + indexed reads
        alt score < 40: COMPLETED
            API->>DB: INSERT transaction + stored response, DEBIT/CREDIT entries, balances, stats
        else 40 ≤ score < 80: FLAGGED
            API->>DB: INSERT transaction + alerts, held_amount += amount
        else score ≥ 80: REJECTED
            API->>DB: INSERT transaction + alerts (nothing moves)
        end
        API->>DB: COMMIT (UNIQUE violation → rollback, replay the winner)
        API->>R: SET COMPLETED response EX 86400 (best effort)
        API-->>C: 201 + body
    end
```

Locks are taken in ascending account id order by every money movement (transfers,
reviews, hold expiry), so opposite transfers (A→B and B→A) cannot deadlock. No row
lock is held across a Redis call. A lock wait over `DB_LOCK_TIMEOUT_MS` or a statement
over `DB_STATEMENT_TIMEOUT_MS` rolls back, frees the idempotency key and answers `503`
with `Retry-After`; the client retries with the same key. Validation failures store
nothing and free the key, so a corrected retry can succeed. See ADRs
[0013](docs/adr/0013-idempotency-design.md), [0014](docs/adr/0014-pessimistic-ordered-locking.md)
and [0023](docs/adr/0023-database-timeouts-and-readiness.md).

## Fraud engine

Every transfer is scored by a rule engine before anything moves. Each rule returns a
`RuleResult` (code, triggered, score, details). The engine adds up the weights of the
triggered rules, caps the total at 100 and maps it to an outcome:

| Score | Outcome | Money |
|-------|---------|-------|
| `< FRAUD_FLAG_THRESHOLD` (40) | COMPLETED | Moves now |
| `40 – 79` | FLAGGED | Held (`held_amount`) until an analyst approves or rejects |
| `≥ FRAUD_REJECT_THRESHOLD` (80) | REJECTED | Nothing moves |

| Rule | Fires when (defaults) | Weight | Data |
|------|-----------------------|--------|------|
| `VELOCITY` | ≥ 5 transfers from the source account in the last 5 min (this one is the 6th) | 45 | Indexed DB count, under the lock |
| `MULTI_LOCATION` | > 3 distinct countries **or** IP networks (/24, IPv6 /48) per user in 5 min | 50 | Redis sorted set, collected **before** the lock |
| `AMOUNT_ANOMALY` | amount > 5 × mean (≥ 5 past transfers), or z-score > 3 (≥ 10 past transfers) | 45 | `account_stats` (Welford), under the lock |
| `NEW_RECIPIENT_LARGE_AMOUNT` | amount > 5000 and the user has never completed a transfer to this destination | 40 | Indexed DB lookup, under the lock |

The weights are chosen so that **one rule flags and any two rules reject**: the smallest
single weight is 40 (the flag threshold), the largest is 50 (< 80), and the two smallest
add up to 85 (≥ 80). A unit test checks every subset of the four rules against this table.
Every threshold, window and weight is a setting (`FRAUD_VELOCITY_*`, `FRAUD_LOCATION_*`,
`FRAUD_AMOUNT_*`, `FRAUD_NEW_RECIPIENT_*`), and each rule can be disabled.

```mermaid
flowchart TD
    A[POST /transfers, first execution] --> B[Collect location signal in Redis<br/>1 s timeout, no lock held]
    B -->|Redis down| B2[signal unavailable: MULTI_LOCATION skipped]
    B --> C[Lock both accounts, ordered by id]
    B2 --> C
    C --> D[Validate: ownership, status, currency, available balance]
    D --> E[Run each rule; an exception or failed query<br/>becomes rule_error, never a 500]
    E --> F{score = min of 100 and sum of triggered weights}
    F -->|< 40| G[COMPLETED: post DEBIT/CREDIT, update Welford stats]
    F -->|40–79| H[FLAGGED: hold funds, one alert per triggered rule]
    F -->|≥ 80| I[REJECTED: nothing moves, alerts kept for analysis]
    H --> J{Analyst review, four-eyes}
    J -->|approve| K[Release hold, post entries, update stats, alerts DISMISSED]
    J -->|reject| L[Release hold, alerts CONFIRMED]
    J -->|no review in 24 h| M[Worker releases the hold, alerts EXPIRED]
```

Guarantees:
- **No network call under a row lock.** Redis signals are collected before the accounts
  are locked, only on a request's first execution (never on a replay or a 409). Under
  the lock, rules only compute and run cheap indexed reads in the same transaction. A
  regression test records Redis calls and lock windows and fails if they overlap.
- **Fail-open per rule.** A rule that raises, or whose query fails, contributes 0 and is
  recorded with `rule_error`. Each rule's query runs in a SAVEPOINT, so a database
  error can't abort the money transaction. If Redis is down, `MULTI_LOCATION` is skipped
  and the other rules still decide.
- **Explainable.** `transactions.fraud_evaluation` stores every rule result. The
  verdict (`fraud_decision`) never changes after creation; `status` moves on after review.
- **Private.** The initiator only ever sees the final `status`. Scores, rules and
  alerts are only visible on the ANALYST/ADMIN endpoints.
- **Reviews are safe under concurrency.** A review locks the accounts (id order), then
  the transaction row, and re-checks the status. Two analysts racing get exactly one
  decision. Repeating the same decision returns the current state
  (`already_reviewed: true`). The opposite decision returns 409. The initiator can never
  review their own transfer (`four_eyes_violation`). If an account was frozen while the
  transfer was held, approve returns 409 `settlement_blocked` and changes nothing;
  reject always works.

Clients may send `X-Client-Location` (ISO 3166-1 alpha-2) and `X-Device-Id`. The client
IP comes from the connection.

### How to add a rule

1. Create `app/services/fraud/rules/<name>.py` with a subclass of `FraudRule`. Set a
   unique `code` and implement `async evaluate(ctx) -> RuleResult`, using
   `self.hit(**details)` / `self.miss(**details)`. Use only `ctx`: the pre-collected
   signals, `ctx.stats`, `ctx.now` and the read port `ctx.data`. Never call the network.
2. If it needs a new DB read, add it to `FraudReadPort` and `FraudReadRepository`
   (through `_isolated`, so it runs in a SAVEPOINT). It must be served by an index.
3. If it needs an external signal, collect it before the lock, as
   `LocationSignalCollector` does, and pass it in `FraudContext`.
4. Add `FRAUD_<NAME>_ENABLED`, its parameters and its weight to `Settings` and
   `.env.example`, then register it in `app/services/fraud/registry.py`.
5. Add unit tests for the boundaries, update the weight table test, and add an
   integration scenario.

An ML model fits the same contract: a rule whose `evaluate` scores the context with a
loaded model and returns its contribution and the feature attributions as `details`.
See ADR [0015](docs/adr/0015-fraud-rule-engine.md).

## Security

[SECURITY.md](SECURITY.md) holds the threat model (assets, trust boundaries, threats and
their mitigations) and how to report a vulnerability. In short:

- Access tokens live 15 minutes; refresh tokens rotate on every use, are stored as
  SHA-256 hashes, and a reused token revokes its whole family.
- Passwords are hashed with argon2id. Unknown email and wrong password give the same
  answer; repeated failures lock out the email and IP pair (`429`).
- Resources of other users answer 404, so ids cannot be probed. Staff actions on money
  (deposits, freezes, reviews) are written to an append-only audit log.
- In production the app refuses to start with a placeholder secret, debug mode or
  DEBUG logging, and `/docs` is disabled.
- Logs never contain passwords, tokens or authorization headers; a test runs every flow
  and scans the captured logs for them.
- CI runs `pip-audit` on every locked dependency and `bandit` on the code.

## Operations

| Signal | Where |
|--------|-------|
| Logs | JSON on stdout; every line of a request carries `request_id`, and `user_id` / `transaction_id` once known |
| Metrics | `GET /metrics` (API) and port `WORKER_METRICS_PORT` (worker, internal network only); namespace `finguard_` |
| Probes | `/api/v1/health/live`, `/api/v1/health/ready` (Postgres, Redis, migration head) |

Main metrics: `http_requests_total` and `http_request_duration_seconds` (by route
template), `transfers_total` (by outcome), `fraud_decisions_total`,
`fraud_rule_hits_total`, `fraud_rule_errors_total`, `fraud_reviews_total`,
`idempotent_replays_total`, `rate_limit_rejections_total`, `login_lockouts_total`,
`redis_fail_open_total`, `account_lock_wait_seconds`, `job_runs_total`,
`holds_expired_total` and `ledger_discrepancies` (gauge; anything above 0 should page
someone).

The worker (`python -m app.worker`, the `worker` service in Compose) runs two jobs:
- **Hold expiry** (every 60 s): FLAGGED transfers older than `HOLD_EXPIRY_HOURS` are
  released with reason `HOLD_EXPIRED` and their alerts closed as `EXPIRED`, using the
  same ordered locks and status re-check as an analyst review, so a review and the
  expiry can never both settle a transfer.
- **Reconciliation** (every 300 s): verifies the whole ledger and publishes the number
  of discrepancies. It never changes data.

Each job takes a PostgreSQL advisory lock first, so several worker replicas never run
the same job at the same time. See ADR [0024](docs/adr/0024-background-worker.md).

## Testing

```bash
make test-unit          # fast, no Docker needed
make test-integration   # starts throwaway Postgres/Redis (ports 5433/6380), runs integration tests
make test               # everything, with coverage (fails under 85 %)
make check              # what CI runs: lint, mypy --strict, pip-audit, bandit, alembic check, tests
```

- **Unit tests** cover pure logic: money parsing, the fraud rules and the weight table,
  Welford statistics, the rate limiter's quotas, password policy, startup checks,
  error mapping, the OpenAPI document.
- **Integration tests** run the real application against PostgreSQL 16 and Redis 7:
  auth flows, ledger invariants, transfers, idempotency, fraud scenarios, reviews,
  rate limits, timeouts, metrics, migrations and the worker. Each test starts from
  empty tables and a flushed Redis.
- **Concurrency tests** fire real simultaneous requests: the same key 30 times at once
  (money moves once), 50 transfers racing for one balance (no overdraft), opposite
  transfers (no deadlock), two analysts reviewing the same transfer (one decision),
  spending held funds during a review, hold expiry racing approvals, and concurrent
  worker runs.
- **Failure tests** flush or stop Redis mid-flow (the database still guarantees one
  execution), break single fraud rules (fail open), and force lock and statement
  timeouts (`503`, key reusable).
- **Guard tests** fail if Redis is called while account rows are locked, if a list
  endpoint runs more SQL statements for more items (N+1), or if logs contain a secret.

`make test-integration` uses `docker-compose.test.yml` and `.env.test`, which raise the
rate limits and the database timeouts on purpose: the concurrency tests queue hundreds
of requests at once.

## Performance

Measured with k6 on one laptop (Docker Desktop, a single uvicorn process, k6 on the
same machine), 30 s per scenario, 0 % errors. The load-test overlay raises the rate
limits and the velocity rule's threshold so the run measures the API, not the limiter;
both still run on every request.

| Scenario | Clients | req/s | p50 | p95 | p99 |
|----------|---------|-------|-----|-----|-----|
| Login (argon2id) | 10 | 29.8 | 340 ms | 417 ms | 443 ms |
| Transfer, full path | 20 | 88.6 | 221 ms | 273 ms | 351 ms |
| Idempotent replay | 20 | 238.5 | 78 ms | 125 ms | 149 ms |
| 50 payers → one merchant account | 50 | 83.4 | 583 ms | 771 ms | 804 ms |

The hot-account scenario shows the cost of row locks: transfers into one account
commit one after another. [docs/performance.md](docs/performance.md) has the setup,
the caveats and `EXPLAIN (ANALYZE, BUFFERS)` plans for the hot queries; every one uses
an index (`make explain` reproduces them).

## Development

```bash
make install           # uv sync
make lint              # ruff check + format check
make format            # auto-format and fix
make typecheck         # mypy --strict
make audit             # pip-audit + bandit
make revision m="..."  # autogenerate an Alembic migration
```

Notes for Windows with Smart App Control enabled. Smart App Control blocks unsigned native
binaries, which affects several tools:
- Use the python.org Python 3.12 (`uv` setting `python-preference = "only-system"`),
  because uv-managed Python builds are unsigned.
- `pyproject.toml` sets `[tool.uv] no-binary-package = ["mypy"]`. `uv sync` then builds the
  locked mypy as pure Python instead of the mypyc-compiled wheel. Results are identical;
  a full check takes about 30 s instead of about 10 s.
- The Makefile runs tools as `uv run python -m <tool>`, not through uv's `.exe`
  launchers.
- Keep the virtualenv outside OneDrive, for example
  `UV_PROJECT_ENVIRONMENT=C:/Users/<you>/.venvs/finguard`, because sync locks files.
- Use `127.0.0.1`, not `localhost`: Windows tries `::1` first and adds about 2 s to
  every connection.

See [CONTRIBUTING.md](CONTRIBUTING.md) for commit conventions and the review checklist.

## Design decisions

Each significant decision has a short Architecture Decision Record in
[docs/adr](docs/adr/README.md):

| # | Decision |
|---|----------|
| [0001](docs/adr/0001-layered-architecture.md) | Layered architecture |
| [0002](docs/adr/0002-money-representation.md) | Money representation |
| [0003](docs/adr/0003-double-entry-ledger-and-holds.md) | Double-entry ledger and fund holds |
| [0004](docs/adr/0004-two-layer-idempotency.md) | Two-layer idempotency |
| [0005](docs/adr/0005-error-model.md) | Error model |
| [0006](docs/adr/0006-real-infrastructure-in-tests.md) | Real infrastructure in integration tests |
| [0007](docs/adr/0007-authentication-tokens.md) | Authentication tokens |
| [0008](docs/adr/0008-authorization-rbac.md) | Authorization (RBAC) |
| [0009](docs/adr/0009-unit-of-work.md) | Unit of work and transaction boundaries |
| [0010](docs/adr/0010-ledger-as-source-of-truth.md) | Ledger as the source of truth |
| [0011](docs/adr/0011-treasury-system-accounts.md) | Treasury (system) accounts |
| [0012](docs/adr/0012-append-only-enforcement.md) | Append-only enforcement in the database |
| [0013](docs/adr/0013-idempotency-design.md) | Idempotency: Redis fast path, database guarantee |
| [0014](docs/adr/0014-pessimistic-ordered-locking.md) | Pessimistic locking with ordered locks |
| [0015](docs/adr/0015-fraud-rule-engine.md) | Fraud scoring as a rule engine |
| [0016](docs/adr/0016-fraud-fail-open-per-rule.md) | Fraud rules fail open, one rule at a time |
| [0017](docs/adr/0017-fraud-signals-before-locks.md) | Collect fraud signals before taking row locks |
| [0018](docs/adr/0018-hold-and-review.md) | Hold and review for suspicious transfers |
| [0019](docs/adr/0019-four-eyes-review.md) | Four-eyes principle for fraud reviews |
| [0020](docs/adr/0020-rate-limiting.md) | Sliding-window rate limiting before idempotency |
| [0021](docs/adr/0021-http-hardening-and-login-lockout.md) | HTTP hardening, trusted proxies and login lockout |
| [0022](docs/adr/0022-metrics-endpoint-protection.md) | Prometheus metrics behind a static bearer token |
| [0023](docs/adr/0023-database-timeouts-and-readiness.md) | Database timeouts answer 503; readiness checks the schema |
| [0024](docs/adr/0024-background-worker.md) | Background jobs in a separate worker with advisory locks |

## Limitations and future work

- **No FX.** One currency per account; a cross-currency transfer is a 422. Multi-currency
  needs FX rates, a conversion leg in the ledger and rounding rules.
- **Rule-based scoring only.** The rules are explainable but hand-tuned. An ML model
  (trained on analyst decisions, which are already stored per alert) fits the same
  rule contract; it would need feature storage, offline evaluation and drift
  monitoring.
- **No event stream.** Other systems learn about transfers only through the API. A
  transactional outbox table published to Kafka would give exactly-once handoff
  without dual writes.
- **One database.** The ledger grows forever in one table. At scale: partition
  `ledger_entries` by time or account range, keep balances as the cache they already
  are, and archive closed partitions.
- **Hot accounts serialize.** Every transfer into one account takes its row lock (see
  Performance). Split very busy accounts into sub-accounts or credit them
  asynchronously.
- **Single region.** No multi-region failover; the design assumes one primary
  PostgreSQL.
- **Rate limits are global settings.** Per-tenant or per-plan quotas would need a quota
  table and a cache in front of it.
- **Redis outages cost latency.** Every Redis call fails open after
  `REDIS_SOCKET_TIMEOUT_SECONDS`, so a transfer during an outage can take several times
  that timeout. A circuit breaker would skip Redis after the first failures.
- **Small password list.** The common-password check uses an embedded list of a few
  hundred entries. A production system would check a breached-password corpus (for
  example the k-anonymity range API of Have I Been Pwned).
- **Distributed guessing.** Login lockout is per email and IP pair; a botnet spreading
  guesses for one email across many IPs is only slowed by the per-IP limits. A
  per-account counter with CAPTCHA or step-up verification would close that gap.

## License

[MIT](LICENSE)
