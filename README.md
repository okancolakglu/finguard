# FinGuard

[![CI](https://github.com/okancolakglu/finguard/actions/workflows/ci.yml/badge.svg)](https://github.com/okancolakglu/finguard/actions/workflows/ci.yml)

A secure payment-processing and real-time fraud-detection REST API.

**Stack:** Python 3.12 · FastAPI (async) · PostgreSQL 16 (SQLAlchemy 2.0 + asyncpg, Alembic) ·
Redis 7 · Docker Compose · pytest · uv · ruff · mypy --strict

## Highlights (target design)

- **Double-entry ledger.** Every settled transfer writes a DEBIT and a CREDIT entry, and
  reconciliation proves that balances match the ledger.
- **Real-time fraud scoring.** A pluggable rule engine scores each transfer, which ends as
  COMPLETED, FLAGGED (funds held for four-eyes analyst review) or REJECTED. Rules fail
  open, and no network call happens while account rows are locked.
- **Idempotent payments.** Redis provides the fast path and a PostgreSQL unique
  constraint guarantees correctness, so a retried request never moves money twice.
- **Concurrency safety.** Both accounts are locked with `SELECT … FOR UPDATE` in a
  deterministic order, which prevents deadlocks.
- **Security.** JWT access tokens plus rotating refresh tokens with reuse detection,
  RBAC (USER / ANALYST / ADMIN), argon2 password hashing and Redis sliding-window rate
  limiting.

## Quick start

Requires Docker and [uv](https://docs.astral.sh/uv/).

```bash
cp .env.example .env              # then set POSTGRES_PASSWORD and JWT_SECRET_KEY
docker compose up --build -d --wait   # runs migrations, then starts the API
curl http://127.0.0.1:8000/api/v1/health/ready
# {"status":"ready","checks":{"database":"up","redis":"up"}}

# Registration always creates a USER. Create the first ADMIN out of band;
# the password is read from ADMIN_PASSWORD or prompted, never passed as an argument.
docker compose run --rm api python -m app.cli create-admin --email admin@example.org
```

Interactive API docs are at http://127.0.0.1:8000/docs. They are disabled when
`ENVIRONMENT=production`.

## Development

```bash
make install           # uv sync
make lint              # ruff check + format check
make typecheck         # mypy --strict
make test-unit         # fast, no Docker needed
make test-integration  # starts throwaway Postgres/Redis (ports 5433/6380), runs integration tests
make check             # everything CI runs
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

## Architecture

```
router  ->  service  ->  repository  ->  model
 (HTTP)    (rules, owns    (queries,       (SQLAlchemy)
            transaction)    never commits)
```

```
app/
  main.py            app factory + lifespan (engine/Redis created and closed here)
  core/              settings, structured logging, domain exceptions, resources
  api/               deps, error mapping, v1 routers
  middleware/        request ID + access log
  services/          business logic (fraud engine lives in services/fraud/)
  repositories/      data access
  models/ schemas/   ORM models / API contract
  db/ infra/         engine and session, Redis client and Lua scripts
alembic/             migrations
tests/unit           no infrastructure
tests/integration    real PostgreSQL + Redis
docs/adr/            architecture decision records
```

## API

All endpoints are under `/api/v1`. Authenticate with `Authorization: Bearer <access_token>`.

| Method & path                  | Access              | Purpose                                       |
|--------------------------------|---------------------|-----------------------------------------------|
| `POST /auth/register`          | public              | Create a USER (password: 12–128 chars)        |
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

Money is always serialized as a string with four decimals, for example `"125.5000"`.
Request amounts must be strings too. Floats, values <= 0, values with more than four
decimals, and deposits above `MAX_DEPOSIT_AMOUNT` are rejected with 422. System
(treasury) accounts return 404 on every user-facing endpoint.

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
        enum review_status "OPEN | CONFIRMED | DISMISSED"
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

    C->>API: Idempotency-Key, body
    API->>R: SET idem:{user}:{key} IN_PROGRESS NX GET EX 60
    alt key exists
        R-->>API: COMPLETED (same hash)
        API-->>C: stored response + Idempotent-Replayed: true
        Note over API,C: IN_PROGRESS → 409 + Retry-After; other hash → 422
    else lock acquired (or Redis down: warn and continue)
        API->>DB: BEGIN; look up (initiated_by, key)
        API->>R: record + read location window (first execution only)
        API->>DB: SELECT both accounts ORDER BY id FOR UPDATE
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

Locks are taken in ascending account id order by every money movement, so opposite
transfers (A→B and B→A) cannot deadlock. No row lock is held across a Redis call.
Validation failures store nothing and free the key, so a corrected retry can succeed.
See ADRs [0013](docs/adr/0013-idempotency-design.md) and
[0014](docs/adr/0014-pessimistic-ordered-locking.md).

Transfer limits and idempotency timings are configurable: `MAX_TRANSFER_AMOUNT`,
`IDEMPOTENCY_LOCK_TTL_SECONDS`, `IDEMPOTENCY_RESPONSE_TTL_SECONDS`,
`IDEMPOTENCY_RETRY_AFTER_SECONDS` and `REDIS_SOCKET_TIMEOUT_SECONDS`.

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

## Operational endpoints

| Endpoint                   | Purpose                                                  |
|----------------------------|----------------------------------------------------------|
| `GET /api/v1/health/live`  | Liveness: the process is up                              |
| `GET /api/v1/health/ready` | Readiness: Postgres and Redis are reachable (503 if not) |

Every response carries an `X-Request-ID` header. Errors always use the same envelope:

```json
{"error": {"code": "insufficient_funds", "message": "…", "request_id": "…"}}
```

Logs are JSON, carry the request ID, and redact secrets such as passwords, tokens and
authorization headers.

## Design decisions

See [docs/adr](docs/adr/README.md).
