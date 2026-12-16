# 0011. Treasury (system) accounts

- Status: Accepted
- Date: 2026-12-16
- Refines: [0003](0003-double-entry-ledger-and-holds.md)

## Context
In double entry every credit needs a matching debit. Money that enters the system from
outside (a deposit) has no customer account to debit. The ledger needs a counterparty
that represents "the outside world" in each currency.

## Decision
- One **treasury account per currency**, marked `is_system = true` and with no owner.
  These DB constraints enforce it:
  - CHECK `is_system = (owner_id IS NULL)`
  - partial unique index on `currency` `WHERE is_system`, so at most one treasury per
    currency
  - CHECK `is_system OR balance >= 0`, so only customer accounts must stay non-negative
  - CHECK `is_system OR held_amount <= balance`, while `held_amount >= 0` applies to
    every account
- A deposit is `DEBIT treasury, CREDIT customer`. The treasury balance therefore goes
  negative. Its absolute value is the money the platform owes its customers.
- Global invariant: the sum of all balances, treasury included, is zero.
- Treasuries are created lazily on the first deposit in a currency with
  `INSERT … ON CONFLICT DO NOTHING` followed by a re-select. Concurrent first deposits
  converge on the same row and nothing has to be seeded.
- System accounts are invisible to users: every user-facing endpoint returns 404 for
  them, ADMIN included. They are inspected only through admin verification.
- `transactions.source_account_id` of a deposit is the treasury account id.

## Consequences
- Every ledger entry has a real counterparty, so per-transaction and global
  zero-sum checks stay simple.
- The treasury row is a hot spot: every deposit in a currency locks it. That is fine at
  this scale. Sharding treasuries per currency and partition is the known next step.
- Withdrawals, when added, mirror deposits: `DEBIT customer, CREDIT treasury`.
