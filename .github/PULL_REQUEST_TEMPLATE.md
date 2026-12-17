## What and why

<!-- What does this change do, and why is it needed? Link the issue if there is one. -->

## How it was tested

<!-- Tests added or changed, and anything checked by hand (requests, `make demo`). -->

## Checklist

- [ ] Layers respected: router → service → repository → model; no SQL in routers, routers never commit, services own the transaction
- [ ] Money stays `Decimal` / `NUMERIC(19,4)`; no floats
- [ ] Every money movement writes balanced DEBIT and CREDIT entries and locks accounts with `SELECT … FOR UPDATE` in ascending id order
- [ ] No network call (Redis or otherwise) while account rows are locked
- [ ] New errors are domain exceptions with a stable `code`, mapped to the error envelope
- [ ] Nothing logs passwords, tokens, authorization headers or full personal data
- [ ] New settings are in `app/core/config.py` and `.env.example`
- [ ] Schema changes come with an Alembic migration that upgrades and downgrades cleanly
- [ ] Tests added or updated (integration tests against real PostgreSQL and Redis); `make check` passes
- [ ] Significant design decisions have an ADR in `docs/adr/`; README updated if behaviour changed
- [ ] Commits follow Conventional Commits, one logical change each
