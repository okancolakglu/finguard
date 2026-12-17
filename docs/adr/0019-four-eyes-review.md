# 0019. Four-eyes principle for fraud reviews

- Status: Accepted
- Date: 2026-12-17

## Context
Analysts and admins are also users who can send money. Without a guard, an insider
could send a transfer that gets FLAGGED and then approve it themselves. The fraud
control would then be bypassed by exactly the people it is meant to constrain.

## Decision
- A review is refused with 403 `four_eyes_violation` when the reviewer is the
  transfer's initiator. The check runs before any lock is taken.
- Every review requires a note (1–500 characters) and is recorded twice: on the alerts
  (`reviewed_by`, `reviewed_at`, `review_note`) and in the append-only `audit_logs`
  (`transfer.review_approved` / `transfer.review_rejected`, with the decision and alert
  ids).
- The fraud endpoints are ANALYST/ADMIN only; USER receives 403.

## Consequences
- Two people are needed for an insider's flagged transfer. Collusion is still possible;
  the audit trail is the control for that.
- The check compares user ids. Shared or duplicate staff accounts would defeat it, so
  identity hygiene is an operational requirement.
- Possible extension: four-eyes on high-value approvals as well (two approvals above a
  threshold).
