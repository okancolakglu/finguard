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
cp .env.example .env              # then set POSTGRES_PASSWORD
docker compose up --build -d --wait
curl http://127.0.0.1:8000/api/v1/health/ready
# {"status":"ready","checks":{"database":"up","redis":"up"}}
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
