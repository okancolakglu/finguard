# 0003. Double-entry ledger and fund holds

- Status: Superseded in part by [0010](0010-ledger-as-source-of-truth.md) and
  [0011](0011-treasury-system-accounts.md). The "system clearing account" is now one
  treasury account per currency, and the user-facing CHECKs exempt system accounts.
- Date: 2026-12-16

## Context
Balances must be auditable and provably correct. Transfers flagged by fraud detection
must reserve funds without moving them until an analyst decides.

## Decision
- Every settled money movement writes exactly one `DEBIT` and one `CREDIT` row to the
  append-only `ledger_entries` table, in the same transaction as the balance update.
- `accounts.balance` is a denormalized cache; the ledger is the source of truth.
  Reconciliation proves `SUM(credits) - SUM(debits) == balance` per account.
- Money entering or leaving the system (deposits, withdrawals) is booked against a
  **system clearing account**, so every entry has a counterparty. The clearing account is
  exempt from the `balance >= 0` rule (it is expected to go negative).
- `accounts.held_amount` reserves funds; `available = balance - held_amount`.
  DB CHECKs: `balance >= 0`, `held_amount >= 0`, `held_amount <= balance`.
- A **FLAGGED** transfer only increases the source account's `held_amount`; it writes
  **no** ledger entries because no money has moved. On analyst approval the hold is
  released and the DEBIT/CREDIT pair is written; on rejection only the hold is released.

## Consequences
- Reconciliation stays a simple invariant: holds never affect it.
- Any drift between cache and ledger is detectable and points to a bug.
- Every write path must touch two tables atomically; enforced in the service layer.
