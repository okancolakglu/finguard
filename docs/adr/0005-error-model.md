# 0005. Error model

- Status: Accepted
- Date: 2026-12-16

## Context
Clients need machine-readable errors, operators need to correlate a client report with
server logs, and error responses must not leak internals or user data.

## Decision
- Every error response uses one envelope:
  `{"error": {"code": "<stable_snake_case>", "message": "<human text>", "request_id": "<id>"}}`.
- Services raise `DomainError` subclasses grouped into categories (`NotFoundError`,
  `ConflictError`, `BusinessRuleViolationError`, `AuthenticationError`,
  `PermissionDeniedError`). The API layer maps the category to an HTTP status; concrete
  errors override only `code` (e.g. `insufficient_funds`).
- Request validation errors -> 422 `validation_error`, naming the field but never echoing
  the rejected input. Unexpected exceptions -> 500 `internal_error` with a generic message;
  the stack trace goes only to logs.
- `RequestContextMiddleware` assigns an `X-Request-ID` (a client value is accepted only if it
  matches a safe pattern), binds it to every log line and returns it as a response header.
- Logs are structured JSON; a processor redacts values of keys such as `password`, `token`,
  `secret`, `authorization` at any nesting depth.

## Consequences
- One contract for clients and tests; request IDs make support tickets traceable.
- Validation messages are less detailed than FastAPI's default (only the first error is
  described) in exchange for never reflecting input back.
