# 0001. Layered architecture

- Status: Accepted
- Date: 2026-12-16

## Context
A payment API mixes HTTP handling, business rules (fraud, holds, idempotency) and
persistence. If these are interleaved, transactional correctness becomes hard to reason
about and business rules cannot be unit-tested without a web server or a database.

## Decision
Strict dependency direction: `router -> service -> repository -> model`.

- **Routers** translate HTTP to service calls and results to schemas. No SQL, no commits.
- **Services** hold business rules and **own the transaction boundary** (unit of work):
  one service method = one atomic database transaction.
- **Repositories** encapsulate queries. They never commit and know nothing about HTTP.
- **Domain exceptions** (`app.core.exceptions`) carry a stable error `code` but no HTTP
  status; `app.api.errors` maps exception categories to status codes.
- Process-wide resources (engine, Redis client) are created in the FastAPI lifespan and
  injected via dependencies, never imported as module-level globals.

## Consequences
- Business rules are testable without HTTP; the HTTP layer can be swapped or extended.
- Transaction scope is explicit and reviewable in one place per use case.
- More files and some boilerplate compared to "fat routers"; accepted for clarity.
