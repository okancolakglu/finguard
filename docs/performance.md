# Performance

Measured on one developer machine. These numbers show orders of magnitude and where the
costs are; they are not a capacity plan.

## Setup

- **Machine:** Intel Core i7-14650HX (16 cores, 24 threads), 15.6 GB RAM, Windows 11.
- **Docker Desktop** 29.10.2 (WSL 2 VM: 24 CPUs, 7.6 GB). PostgreSQL 16, Redis 7, the
  API and k6 all run as containers on the same machine.
- **API:** one container, **one uvicorn worker process** (the default image command),
  database pool 10 + 10 overflow. A production deployment would run several processes
  or replicas.
- **Load generator:** k6 2.4.0 in Docker (`make loadtest`, script `loadtest/scenarios.js`).
  Four scenarios run one after another, 30 s each, with constant virtual users (VUs):

| Scenario | VUs | What each request does |
|----------|-----|------------------------|
| `login` | 10 | argon2id verification, refresh-token insert, access-token signing |
| `transfers` | 20 | full transfer: rate limit (Lua), idempotency lock, location signal, two ordered row locks, four fraud rules, double-entry posting, response cache |
| `replay` | 20 | the same Idempotency-Key again: answered from the Redis fast path |
| `hot_account` | 50 | 60 payers, **one merchant account** as the destination of every transfer |

**Relaxed limits during the run (stated openly):** the load-test overlay
(`docker-compose.loadtest.yml`) raises every rate limit and the velocity rule's
threshold to 100,000,000. Otherwise the test would measure the limiter and the fraud
holds instead of the API. Both stay in the request path: every request still runs the
rate-limit Lua script and the velocity count query.

## Results

```text
scenario    requests    req/s  p50 ms  p95 ms  p99 ms    errors
login            895     29.8   339.5   417.0   442.5     0.00%
transfers       2659     88.6   220.8   272.8   350.8     0.00%
replay          7155    238.5    78.0   125.0   148.6     0.00%
hot_account     2503     83.4   582.8   771.0   804.4     0.00%
```

All checks passed (every transfer returned 201; every replay carried
`Idempotent-Replayed: true`); error rate 0 % in every scenario.

Reading the numbers:
- **Login is CPU-bound by design.** argon2id is deliberately expensive. About 30 logins/s
  on one process is the cost of making offline guessing expensive. More processes scale
  it linearly.
- **A transfer costs about 11 ms of CPU and I/O in this single process:** 88 req/s at a
  p95 of 273 ms with 20 concurrent clients means requests mostly queue for the one
  event loop. Each transfer makes five Redis calls and 13 SQL statements in one
  transaction.
- **Replays are about 3x cheaper** than new transfers: no database transaction, no
  locks, one Redis read.
- **The hot account shows the price of correctness.** Every transfer to the merchant
  takes the merchant row's `FOR UPDATE` lock, so those transfers commit strictly one
  after another. With 50 clients, p95 rises to 771 ms while throughput stays at the
  same level as independent transfers. Remedies for a real hot merchant: split it into
  several sub-accounts that are summed for reporting, or credit it asynchronously from
  a queue (the ledger stays correct either way).

Caveats: a single node on a laptop, Docker Desktop on Windows (virtualised networking
and I/O), the load generator competes for the same CPU, small data volumes (about 11,000
transactions after the run), no warm-up period. Absolute numbers on Linux servers with
several API processes will be higher. The relative costs are the point.

## Query plans

`make explain` runs `EXPLAIN (ANALYZE, BUFFERS)` on the hot queries against the compose
database after the load test, using the same query builders as the repositories.
50,000 synthetic fraud alerts (about 10 % OPEN) are inserted for the alert queries
inside a transaction that is rolled back.

Data at the time of the run: 10,780 transactions, 21,556 ledger entries; the hottest
account has 2,788 ledger entries.

Findings:
- Every hot path uses an index: the ordered account lock (primary key, then sort by id,
  2 rows), the velocity count (`ix_transactions_source_account_id_created_at`), the
  new-recipient check (`ix_transactions_initiated_by_destination_account_id`), the
  ledger page (backward scan of `uq_ledger_entries_account_id_entry_seq`, so pages do
  not slow down with history) and the OPEN alert queue
  (`ix_fraud_alerts_review_status_created_at`).
- **Fixed:** the unfiltered alert list (`GET /fraud/alerts` without a status) used a
  sequential scan plus a top-N sort, 11.1 ms at 50,000 alerts and growing linearly.
  Migration 0007 adds `ix_fraud_alerts_created_at_id`; the same query is now a backward
  index scan in 0.04 ms.
- **No N+1:** `tests/integration/test_query_counts.py` counts SQL statements and asserts
  that the transfer list, the alert lists and the ledger page run the same number of
  statements for 2 and for 20 items.

### Ordered account lock (both accounts of a transfer)

```text

LockRows  (cost=13.99..14.01 rows=2 width=72) (actual time=0.043..0.045 rows=2 loops=1)
  Buffers: shared hit=8
  ->  Sort  (cost=13.99..13.99 rows=2 width=72) (actual time=0.040..0.040 rows=2 loops=1)
        Sort Key: id
        Sort Method: quicksort  Memory: 25kB
        Buffers: shared hit=4
        ->  Bitmap Heap Scan on accounts  (cost=8.31..13.98 rows=2 width=72) (actual time=0.029..0.031 rows=2 loops=1)
              Recheck Cond: (id = ANY ('{40459714-1796-4b62-8912-3239319a1e1a,5f24a5e0-c01d-496f-9b51-391d2e713bcd}'::uuid[]))
              Heap Blocks: exact=2
              Buffers: shared hit=4
              ->  Bitmap Index Scan on pk_accounts  (cost=0.00..8.30 rows=2 width=0) (actual time=0.024..0.024 rows=2 loops=1)
                    Index Cond: (id = ANY ('{40459714-1796-4b62-8912-3239319a1e1a,5f24a5e0-c01d-496f-9b51-391d2e713bcd}'::uuid[]))
                    Buffers: shared hit=2
Planning:
  Buffers: shared hit=32
Planning Time: 0.256 ms
Execution Time: 0.104 ms
```

### Velocity rule: transfers from one source in the last 5 minutes

```text
Aggregate  (cost=544.14..544.15 rows=1 width=8) (actual time=0.136..0.137 rows=1 loops=1)
  Buffers: shared hit=87
  ->  Bitmap Heap Scan on transactions  (cost=10.14..543.69 rows=179 width=0) (actual time=0.019..0.129 rows=183 loops=1)
        Recheck Cond: ((source_account_id = '40459714-1796-4b62-8912-3239319a1e1a'::uuid) AND (created_at >= '2026-12-17 08:50:52.91931+00'::timestamp with time zone))
        Filter: (type = 'TRANSFER'::transaction_type)
        Heap Blocks: exact=85
        Buffers: shared hit=87
        ->  Bitmap Index Scan on ix_transactions_source_account_id_created_at  (cost=0.00..10.10 rows=181 width=0) (actual time=0.010..0.011 rows=183 loops=1)
              Index Cond: ((source_account_id = '40459714-1796-4b62-8912-3239319a1e1a'::uuid) AND (created_at >= '2026-12-17 08:50:52.91931+00'::timestamp with time zone))
              Buffers: shared hit=2
Planning:
  Buffers: shared hit=4
Planning Time: 0.085 ms
Execution Time: 0.165 ms
```

### New-recipient rule: completed transfer to this destination before?

```text
Result  (cost=6.31..6.32 rows=1 width=1) (actual time=0.044..0.044 rows=1 loops=1)
  Buffers: shared hit=3
  InitPlan 1 (returns $0)
    ->  Index Scan using ix_transactions_initiated_by_destination_account_id on transactions  (cost=0.29..12.33 rows=2 width=0) (actual time=0.043..0.043 rows=1 loops=1)
          Index Cond: ((initiated_by = '71e99226-6a7d-472e-9afc-48944397dee3'::uuid) AND (destination_account_id = '75e0130a-2789-42a9-9416-c271d9a76168'::uuid))
          Filter: ((type = 'TRANSFER'::transaction_type) AND (status = 'COMPLETED'::transaction_status))
          Buffers: shared hit=3
Planning:
  Buffers: shared hit=4
Planning Time: 0.084 ms
Execution Time: 0.056 ms
```

### Ledger page of the hottest account (first page, 50 rows)

```text
Limit  (cost=0.29..24.01 rows=50 width=79) (actual time=0.014..0.040 rows=50 loops=1)
  Buffers: shared hit=52
  ->  Index Scan Backward using uq_ledger_entries_account_id_entry_seq on ledger_entries  (cost=0.29..1323.32 rows=2788 width=79) (actual time=0.013..0.037 rows=50 loops=1)
        Index Cond: (account_id = '5f24a5e0-c01d-496f-9b51-391d2e713bcd'::uuid)
        Buffers: shared hit=52
Planning:
  Buffers: shared hit=15
Planning Time: 0.132 ms
Execution Time: 0.052 ms
```

### Analyst queue: OPEN alerts, newest first (50 rows)

```text
Limit  (cost=0.41..34.34 rows=50 width=99) (actual time=0.014..0.049 rows=50 loops=1)
  Buffers: shared hit=20
  ->  Index Scan Backward using ix_fraud_alerts_review_status_created_at on fraud_alerts  (cost=0.41..3370.28 rows=4967 width=99) (actual time=0.014..0.047 rows=50 loops=1)
        Index Cond: (review_status = 'OPEN'::alert_review_status)
        Buffers: shared hit=20
Planning:
  Buffers: shared hit=90
Planning Time: 0.432 ms
Execution Time: 0.061 ms
```

### All alerts, newest first (50 rows)

```text
Limit  (cost=0.41..6.86 rows=50 width=99) (actual time=0.015..0.032 rows=50 loops=1)
  Buffers: shared hit=87
  ->  Index Scan Backward using ix_fraud_alerts_created_at_id on fraud_alerts  (cost=0.41..6450.88 rows=50004 width=99) (actual time=0.014..0.029 rows=50 loops=1)
        Buffers: shared hit=87
Planning Time: 0.030 ms
Execution Time: 0.044 ms
```
