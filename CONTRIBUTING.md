# Contributing

## Set-up

Requirements: Python 3.12, [uv](https://docs.astral.sh/uv/), Docker and GNU make (or
run the commands behind each target by hand; see the README).

```bash
make install            # uv sync (runtime + dev dependencies)
make test-services      # throwaway Postgres (5433) and Redis (6380) for integration tests
make check              # lint, mypy --strict, pip-audit, bandit, tests with coverage
```

Git hooks run ruff, ruff format, mypy and basic file checks (whitespace, YAML/TOML
syntax, merge markers, private keys, large files) before every commit. pre-commit is
not a project dependency; run it through `uvx`:

```bash
uvx pre-commit install           # once per clone
uvx pre-commit run --all-files   # everything, e.g. after changing the hook config
```

The mypy hook calls `uv run --frozen python -m mypy`, like the Makefile, so it uses the
locked dependencies and works on Windows with Smart App Control (see the README).

## Rules of the codebase

- **Layers:** router → service → repository → model. Routers hold no SQL and never
  commit; repositories know nothing about HTTP; services own the transaction.
- **Money** is `Decimal` in Python and `NUMERIC(19,4)` in the database. Never a float.
- **Every money movement** writes balanced DEBIT and CREDIT ledger entries and locks
  the accounts involved with `SELECT … FOR UPDATE` in ascending id order.
- **No network call while account rows are locked.** Collect Redis signals before the
  lock; `test_no_redis_call_happens_while_account_rows_are_locked` enforces it.
- **Errors** are domain exceptions with a stable `code`, mapped to the error envelope
  in one place (`app/api/errors.py`).
- **Never log** passwords, tokens, authorization headers or full personal data.
- **Configuration** comes from the environment; every new setting goes into
  `app/core/config.py` and `.env.example`.
- **Schema changes** come with an Alembic migration (`make revision m="..."`) that
  upgrades and downgrades cleanly; CI runs `alembic check`.

## Tests

Every change ships with tests. Integration tests run against real PostgreSQL and Redis,
never SQLite or mocks of them. A bug fix starts with a test that fails without the fix.
Coverage must stay at or above 85 % (the suite fails below it).

## Commits and pull requests

- [Conventional Commits](https://www.conventionalcommits.org/): `feat(scope): …`,
  `fix(scope): …`, `docs: …`, `test: …`, `perf: …`, `ci: …`, `build: …`.
- One logical change per commit; each commit builds and passes the suite on its own.
- Significant design decisions get an Architecture Decision Record in `docs/adr/`
  (context, decision, consequences), and the README stays in step with the code.
- Pull requests describe the change, how it was tested and any migration or
  configuration it needs.

## Reporting security issues

Please do not open a public issue; see [SECURITY.md](SECURITY.md).
