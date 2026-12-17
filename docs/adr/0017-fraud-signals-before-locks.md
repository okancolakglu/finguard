# 0017. Collect network-backed fraud signals before taking row locks

- Status: Accepted
- Date: 2026-12-17

## Context
Transfers hold `FOR UPDATE` locks on both accounts while they validate, score and write
(ADR-0014). Some fraud signals live in Redis (the per-user location window). If a rule
called Redis while the locks are held, every Redis timeout (up to 1 s, retried once)
would turn into lock hold time. Every other transfer on those accounts, hot merchant
accounts included, would queue behind it. A slow dependency would become a database
convoy.

## Decision
- **No network calls while account rows are locked.** That covers Redis or anything
  else.
- `LocationSignalCollector` records and reads the location window **before** the
  locks. It runs only on a request's first execution: never for a replay or a 409, so
  retries do not inflate the signal. Attempts that later fail validation are still
  recorded, because they are evidence too.
- Under the lock, rules may only use the pre-collected signals, compute, and run cheap
  indexed reads through the same database transaction (`FraudReadPort`).
- A regression test patches the Redis client, the ordered account lock and
  commit/rollback, then drives transfers, replays, failures and reviews. It fails if any
  Redis call lands inside a lock window. A deliberate violation makes it fail.

## Consequences
- Signals can be slightly stale: they reflect the moment before the lock, not the
  moment of the decision. For a 5-minute window that difference does not matter.
- Recording before validation means a burst of rejected attempts from new locations
  still counts. That is intended.
- Any new external signal (device reputation, IP geolocation) must follow the same
  pattern: collect first, then lock.
