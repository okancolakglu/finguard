# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/).

## [Unreleased]

## [1.1.1] - 2026-12-17

### Fixed

- The worker closes its metrics listener when its task is cancelled. Before, the
  socket stayed open until garbage collection, which failed the test suite on Linux
  with an unraisable `ResourceWarning`. Shutdown on SIGTERM and SIGINT is unchanged.
- `npm run lint` passes again: the lint exception for the focusable code sample on the
  landing page now applies to its `tabIndex` attribute.

## [1.1.0] - 2026-12-17

### Added

- Web console (`web/`): React 18, TypeScript, Vite, TanStack Query and Tailwind, served
  by nginx on 127.0.0.1:8080 with the API proxied on the same origin. Customer
  dashboard, ledger, transfers with visible idempotency keys and safe retries; fraud
  queue, alert detail with every rule's result, review with a required note and fraud
  statistics; admin console with ledger verification, health, deposits, freezes and
  role changes. Light and dark themes, WCAG 2.1 AA, keyboard and screen-reader support.
- API types generated from `/openapi.json`, checked against the running API in CI.
- `make seed` (`scripts/seed_demo.py`): local-only demo accounts, deposits, completed
  transfers, an open fraud alert and a rejected transfer; safe to re-run.
- Vitest unit tests and Playwright end-to-end tests (including accessibility checks and
  per-client lockout behind the proxy); new `web` and `e2e` CI jobs.
- ADRs 0025 (web console architecture) and 0026 (browser token storage).
- README screenshots of the console in both themes and on a phone, a short demo of a
  held transfer being approved, and a social preview image (`docs/images/`).

### Changed

- The compose network has a fixed subnet; the web proxy has a fixed address and
  `TRUSTED_PROXIES` trusts only that address (derived from `WEB_PROXY_IP` as a `/32`;
  the subnet and address are set in `.env`), so per-IP limits and the login lockout
  follow the real client. Run `docker compose down` once before upgrading an existing
  stack (volumes are kept).
- `bandit` scans `scripts/` as well as `app/`.
- The README has a troubleshooting list (overlapping address pools, the network
  upgrade, ports in use).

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
