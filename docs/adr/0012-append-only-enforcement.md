# 0012. Append-only enforcement in the database

- Status: Accepted
- Date: 2026-12-16

## Context
The ledger and the audit trail are only trustworthy if past rows never change.
Application code that never issues `UPDATE`/`DELETE` is not enough. A future bug, an ORM
cascade, an admin script or someone in `psql` could still rewrite history.

## Decision
- A PL/pgSQL function `reject_row_mutation()` raises an exception. `BEFORE UPDATE OR
  DELETE … FOR EACH ROW` triggers attach it to `ledger_entries`
  (`ledger_entries_append_only`) and `audit_logs` (`audit_logs_append_only`).
- Corrections are made by appending reversing entries, never by editing rows.
- `TRUNCATE` is deliberately not blocked. Row triggers do not fire on it, and the test
  suite relies on it to reset state. Production would revoke `TRUNCATE` (and table
  ownership) from the application role.
- Integration tests prove the guarantee with raw SQL `UPDATE` and `DELETE`, which
  bypass the ORM.
- Audit rows are written inside the same unit of work as the change they describe, so
  an audit record exists exactly when the change committed.

## Consequences
- The guarantee holds for every client, not just this codebase.
- A superuser can still disable the trigger. Defending against that is a job for
  database permissions and external log shipping, not for application design.
- Mistakes can never be "fixed in place". Tooling must create compensating entries.
