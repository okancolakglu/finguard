# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/).

## [1.0.0] - 2026-12-17

### Added

- REST API under `/api/v1` with an OpenAPI description, error examples and request
  examples; interactive docs at `/docs` outside production.
- Registration, login, refresh-token rotation and logout; RBAC with USER, ANALYST and
  ADMIN; `create-admin` CLI command.
- Single-currency accounts with balance and held amount; admin freeze and unfreeze.
- Double-entry, append-only ledger with treasury accounts, admin deposits, keyset
  ledger pages and a reconciliation endpoint.
- Idempotent transfers with a Redis fast path and a database uniqueness guarantee,
  replaying the original response with `Idempotent-Replayed: true`.
- Ordered `SELECT … FOR UPDATE` locking for every money movement.
- Fraud engine with four configurable rules (velocity, multiple locations, amount
  anomaly with Welford statistics, large payment to a new recipient), per-rule fail
  open and a stored explanation of every decision.
- FLAGGED transfers hold funds until an analyst approves or rejects them (four-eyes);
  alert queue, alert details and fraud statistics for analysts.
- Sliding-window rate limits in Redis (per user, per IP, stricter for transfers and
  login) with `429`, `Retry-After` and `X-RateLimit-*` headers.
- Login lockout per email and IP address.
- Prometheus metrics at `/metrics` behind a bearer token; JSON logs carrying request,
  user and transaction ids.
- Readiness probe covering PostgreSQL, Redis and the migration head.
- Background worker that releases holds unreviewed after 24 hours and reconciles the
  ledger periodically, guarded by PostgreSQL advisory locks.
- Audit log for staff actions on money and accounts.
- k6 load-test scenarios, `EXPLAIN (ANALYZE, BUFFERS)` script and a performance report.
- `make demo` end-to-end walkthrough and a request collection for the VS Code REST
  Client.
- Docker image, Docker Compose stack and a CI pipeline running lint, type checks,
  security scans, tests with coverage, a migration check and a Compose smoke test with
  the demo.
- `scripts/demo.ps1`, the demo walkthrough for Windows without a POSIX shell.
- README walkthrough with curl (bash) and PowerShell commands, from registration to the
  ledger check.
- pre-commit hooks for ruff, ruff format, mypy and basic file checks.
- Dependabot configuration for Python dependencies, GitHub Actions and the Docker base
  images.
- Issue forms, a pull request template and project metadata (license, authors, URLs)
  in `pyproject.toml`.

### Changed

- Database lock waits and statements are bounded; a timeout answers `503` with
  `Retry-After` and leaves the idempotency key reusable.
- The client IP comes from `X-Forwarded-For` only when the direct peer is a configured
  trusted proxy; uvicorn no longer trusts proxy headers on its own.
- The unfiltered fraud alert list is served by an index on `(created_at, id)`.

### Security

- argon2id password hashing and a NIST-style password policy (length, common passwords,
  sequences, repetition, email local part).
- Refresh tokens stored as SHA-256 hashes; reuse of a rotated token revokes its whole
  family.
- Resources of other users answer 404 instead of 403.
- Security headers on every response, request body size limit and a strict CORS
  allow-list.
- The application refuses to start in production with placeholder secrets, debug mode
  or DEBUG logging.
- Secrets, tokens and passwords are redacted from logs; a test scans the logs of every
  flow for them.
- `pip-audit` and `bandit` run in CI; threat model in `SECURITY.md`.
