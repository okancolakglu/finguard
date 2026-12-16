# 0002. Money representation

- Status: Accepted
- Date: 2026-12-16

## Context
Binary floating point cannot represent most decimal fractions exactly
(`0.1 + 0.2 != 0.3`). Rounding errors in balances are unacceptable in a ledger.

## Decision
- Database: `NUMERIC(19,4)` for every monetary column.
- Python: `decimal.Decimal` end to end; `float` is never used for money.
- API: amounts are serialized as JSON **strings** (e.g. `"125.5000"`) so clients do not
  parse them into floats.
- One currency per account (ISO 4217 code). Cross-currency transfers are rejected with
  422; there is no FX conversion.

## Consequences
- Exact arithmetic and exact equality checks (required for ledger reconciliation).
- 4 decimal places covers sub-cent precision for fees and interest.
- Clients must handle string amounts; documented in the API schema.
