# 0018. Hold and review for suspicious transfers

- Status: Accepted
- Date: 2026-12-17

## Context
Between "clearly fine" and "clearly fraud" lies a grey zone. The options are:
- **Flag and pass:** move the money, flag it for later review. Good for the customer,
  but a confirmed fraud has to be recovered after the fact, often impossibly.
- **Reject everything suspicious:** safe but many false positives, and angry customers.
- **Hold and review:** reserve the funds, move nothing, and let a human decide.

## Decision
- Scores in `[FRAUD_FLAG_THRESHOLD, FRAUD_REJECT_THRESHOLD)` produce FLAGGED. The amount is
  added to the source's `held_amount`, no ledger entries are written, and
  `available = balance − held` immediately prevents spending the money elsewhere.
- **Approve** (under ordered account locks, then the transaction row lock): release
  the hold, post the DEBIT/CREDIT entries, update account statistics, close the
  alerts as DISMISSED, write an audit log entry, commit once.
- **Reject:** release the hold, nothing moves, alerts CONFIRMED, audit log entry.
- The status is re-checked under the lock. A second reviewer with the same decision
  gets the current state; with the opposite decision gets a 409.
- If an account was frozen or closed while the transfer was held, approve fails with
  409 `settlement_blocked` and changes nothing. The transfer stays held, and reject
  always works, so funds are never stuck.
- Engine-REJECTED transfers are final. Their alerts stay OPEN for analysis but are not
  reviewable.

## Consequences
- The customer waits for a human on FLAGGED transfers. Analyst capacity and SLAs become
  an operational concern (queue: `GET /fraud/alerts?review_status=OPEN`).
- Held funds are a liability, so holds expire: the background worker releases FLAGGED
  transfers not reviewed within `HOLD_EXPIRY_HOURS` (default 24). The transfer becomes
  REJECTED (`HOLD_EXPIRED`), its alerts EXPIRED, and an audit entry records the system
  as the actor (ADR-0024). DISMISSED keeps meaning "an analyst judged it legitimate".
- The ledger stays clean: it only records money that actually moved, and the
  reconciliation checks that `held_amount` equals the sum of open FLAGGED transfers.
