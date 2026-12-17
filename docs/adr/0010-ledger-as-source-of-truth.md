# 0010. Ledger as the source of truth

- Status: Accepted
- Date: 2026-12-16
- Refines: [0003](0003-double-entry-ledger-and-holds.md)

## Context
A balance stored in a single column can be overwritten by a bug, a bad migration or a
manual fix, and nothing shows what it was before or why it changed. Auditors, support
staff and reconciliation jobs need to rebuild any balance at any point in time.

## Decision
- `ledger_entries` is the system of record. `accounts.balance` is a cache, updated in
  the same transaction by `post_double_entry`, the only code path that moves money.
- Every movement is one `transactions` row plus exactly two entries (DEBIT and CREDIT)
  for the same amount and currency.
- Each entry has a per-account, gap-free `entry_seq` (`UNIQUE(account_id, entry_seq)`)
  and a `balance_after` snapshot. The sequence gives a total order without trusting
  clocks, and `balance_after` makes the history self-checking.
- `LedgerIntegrityService` checks these invariants and returns a structured list of
  discrepancies, which is empty when the ledger is healthy:
  1. per account, `SUM(credits) - SUM(debits) == balance`
  2. per transaction, the signed entries sum to zero
  3. the `balance_after` chain is continuous: each entry's value is the previous
     entry's value plus or minus its own amount
  4. the sum of all balances, treasury included, is zero
  5. per account, `held_amount` equals the sum of its FLAGGED transfers
  It is exposed to admins as `GET /admin/ledger/verify`.
- Ledger history is read with keyset pagination on `entry_seq`, newest first, through an
  opaque cursor. Offset pagination skips or repeats rows when entries are inserted
  between pages, and it gets slower the deeper you page.
- Deposits are **not idempotent**. A retried admin deposit books twice. Transfers are
  idempotent ([0013](0013-idempotency-design.md)). Deposits can reuse the same
  mechanism (key + stored response on the transaction row) later.

## Consequences
- Any drift between the cache and the ledger can be detected and pinpointed.
- Writes touch three tables plus two row locks. This is acceptable for an OLTP payment
  workload.
- `verify_all` scans the whole ledger. At scale it would run against a replica or check
  incrementally from a checkpoint.
