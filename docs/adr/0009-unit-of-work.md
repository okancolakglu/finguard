# 0009. Unit of work and transaction boundaries

- Status: Accepted
- Date: 2026-12-16

## Context
A use case often touches several tables: for example, rotate a refresh token and
insert its successor, or write a transfer, two balances and two ledger
entries. All of these writes must commit together or not at all, and the decision
must sit in one obvious place.

## Decision
- Each request gets one `AsyncSession`, wrapped in a `UnitOfWork` that exposes the
  repositories. The FastAPI dependency closes the session when the request ends, and
  anything not committed is rolled back.
- **Services call `uow.commit()` exactly once, when the use case succeeds.**
  Repositories only `flush()`, which surfaces constraint violations early. Routers
  never commit.
- Uniqueness is enforced by database constraints, not by "SELECT then INSERT".
  Repositories translate a violated constraint, identified by its deterministic
  name, into a domain error such as `EmailAlreadyRegisteredError`.
- Rows that will be modified are read with `SELECT … FOR UPDATE` and
  `populate_existing`, so the lock is always taken and the data is fresh.
- `expire_on_commit=False`, so returned objects remain readable after commit;
  lazy loading is not allowed under asyncio.

## Consequences
- An exception anywhere in a request leaves the database unchanged.
- A service that must persist something before failing, such as revoking a token
  family on reuse, must commit explicitly before raising. This case is rare,
  deliberate and commented.
- Integration tests reset the database with `TRUNCATE` instead of wrapping each test
  in a rolled-back transaction, because services really commit.
