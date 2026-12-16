# 0006. Real infrastructure in integration tests

- Status: Accepted
- Date: 2026-12-16

## Context
The critical guarantees of this system (row locks, CHECK constraints, unique constraints,
`NUMERIC` arithmetic, Lua scripts) are database- and Redis-specific. SQLite or fakes would
let tests pass while production fails.

## Decision
- Integration tests run against real PostgreSQL 16 and Redis 7.
- Locally: throwaway containers from `docker-compose.test.yml` (ports 5433/6380, data on
  tmpfs), independent of the main stack and its `.env`. In CI: identical images as GitHub
  Actions service containers.
- Connection settings come from `.env.test`; real environment variables override them.
- Tests under `tests/integration` are auto-marked `integration`, so `pytest -m "not integration"`
  runs the fast unit suite without Docker.

## Consequences
- Tests verify real locking and constraint behaviour.
- Running the full suite requires Docker; slower than in-memory fakes.
