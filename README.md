# FinGuard

[![CI](https://github.com/okancolakglu/finguard/actions/workflows/ci.yml/badge.svg)](https://github.com/okancolakglu/finguard/actions/workflows/ci.yml)

A secure payment-processing and real-time fraud-detection REST API.

**Stack:** Python 3.12 · FastAPI (async) · PostgreSQL 16 (SQLAlchemy 2.0 + asyncpg, Alembic) ·
Redis 7 · Docker Compose · pytest · uv · ruff · mypy --strict

## Highlights (target design)

- **Double-entry ledger.** Every settled transfer writes a DEBIT and a CREDIT entry, and
  reconciliation proves that balances match the ledger.
- **Real-time fraud scoring.** Each transfer ends as COMPLETED, FLAGGED (funds held for
  analyst review) or REJECTED.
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
        inet ip_address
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
    participant F as FraudEvaluator

    C->>API: Idempotency-Key, body
    API->>R: SET idem:{user}:{key} IN_PROGRESS NX GET EX 60
    alt key exists
        R-->>API: COMPLETED (same hash)
        API-->>C: stored response + Idempotent-Replayed: true
        Note over API,C: IN_PROGRESS → 409 + Retry-After; other hash → 422
    else lock acquired (or Redis down: warn and continue)
        API->>DB: BEGIN; look up (initiated_by, key)
        API->>DB: SELECT both accounts ORDER BY id FOR UPDATE
        API->>DB: look up the key again (a duplicate may have committed meanwhile)
        API->>API: ownership (404), ACTIVE, currency, available balance
        API->>F: evaluate(context) → score
        alt score < 40: COMPLETED
            API->>DB: INSERT transaction + stored response, DEBIT/CREDIT entries, balances
        else 40 ≤ score < 80: FLAGGED
            API->>DB: INSERT transaction, held_amount += amount
        else score ≥ 80: REJECTED
            API->>DB: INSERT transaction (nothing moves)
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
