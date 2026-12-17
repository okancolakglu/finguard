# 0014. Pessimistic locking with ordered locks, not optimistic versioning

- Status: Accepted
- Date: 2026-12-17

## Context
Two transfers can debit the same account at the same time. Two transfers in opposite
directions (A→B and B→A) touch the same pair of rows in the opposite order. Without
coordination this leads to lost updates (both read 100, both write 100 − x) or
overdrafts. With naive locking it leads to deadlocks.

There are two standard answers:
- **Optimistic concurrency.** Keep a version column and use `UPDATE … WHERE version = n`.
  On conflict, retry the whole use case.
- **Pessimistic locking.** `SELECT … FOR UPDATE` both rows, then validate and write.

## Decision
- Pessimistic locking. Both accounts are locked in **one** statement,
  `SELECT … WHERE id IN (a, b) ORDER BY id FOR UPDATE` (`get_for_update_ordered`).
  Postgres locks the rows in the order the sorted result is produced.
- All money movements use this same primitive: transfers, deposits (treasury + account)
  and settlement. So every transaction acquires account locks in the same global order
  (ascending id). Deadlocks need a wait-for cycle, and a global order makes a cycle
  impossible.
- Validation (balance, status, currency) runs after the locks are held. The balance read
  then cannot change before the write.
- Lock hold time stays short. Cheap checks run before locking, nothing calls the network
  while locks are held, and the transaction commits right after the writes.
- **Global lock order: accounts (ascending id), then the transaction row.** An
  analyst review reads the transfer without a lock, locks both accounts with the same
  ordered primitive, then locks the transaction row (`FOR UPDATE`) and re-checks its
  status. Two analysts deciding the same case are serialised on the account locks.
  No code path locks a transaction row before an account, so no cycle is possible.

## Why not optimistic for money
- Hot accounts (a merchant, a treasury) are exactly where conflicts are frequent.
  Optimistic retries then turn contention into wasted work and tail latency, and they
  can starve one writer.
- A retry re-runs fraud scoring and other side effects. Every step would have to be
  safe to repeat.
- A lock makes the invariant "validated against the balance I am about to change" hold
  by construction, and the concurrency tests show it directly.

## Consequences
- Throughput on a single hot account is bounded by one transaction at a time.
  Sharding hot accounts or batching is the known next step.
- Integration tests run 100+100 opposite-direction transfers with no deadlock (a deadlock
  would surface as a 500 or a timeout), and 50 concurrent debits that never overdraw.
- `FOR NO KEY UPDATE` would be a refinement. It does not conflict with the `KEY SHARE`
  locks that foreign-key checks take on referenced accounts. The design
  keeps `FOR UPDATE`, which is correct and simpler to explain.
