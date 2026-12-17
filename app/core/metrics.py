"""Prometheus metrics. Label values are bounded sets (route templates, enums, rule
codes), never ids or free text, so cardinality stays fixed."""

from typing import Final

from prometheus_client import Counter, Gauge, Histogram

_NAMESPACE: Final = "finguard"

HTTP_REQUESTS = Counter(
    "http_requests_total",
    "HTTP requests by method, route template and status code.",
    ["method", "route", "status"],
    namespace=_NAMESPACE,
)
HTTP_LATENCY = Histogram(
    "http_request_duration_seconds",
    "HTTP request latency by method and route template.",
    ["method", "route"],
    namespace=_NAMESPACE,
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10),
)
TRANSFERS = Counter(
    "transfers_total",
    "Transfers created, by their status when the request finished.",
    ["status"],
    namespace=_NAMESPACE,
)
FRAUD_DECISIONS = Counter(
    "fraud_decisions_total",
    "Fraud engine verdicts on new transfers.",
    ["decision"],
    namespace=_NAMESPACE,
)
FRAUD_RULE_HITS = Counter(
    "fraud_rule_hits_total",
    "Triggered fraud rules on new transfers.",
    ["rule"],
    namespace=_NAMESPACE,
)
FRAUD_RULE_ERRORS = Counter(
    "fraud_rule_errors_total",
    "Fraud rules skipped because they failed or their signal was unavailable.",
    ["rule"],
    namespace=_NAMESPACE,
)
FRAUD_REVIEWS = Counter(
    "fraud_reviews_total",
    "Analyst decisions on flagged transfers.",
    ["decision"],
    namespace=_NAMESPACE,
)
IDEMPOTENT_REPLAYS = Counter(
    "idempotent_replays_total",
    "Transfer requests answered with a stored response.",
    namespace=_NAMESPACE,
)
RATE_LIMITED = Counter(
    "rate_limit_rejections_total",
    "Requests rejected with 429 by a rate-limit policy.",
    ["policy"],
    namespace=_NAMESPACE,
)
LOGIN_LOCKOUTS = Counter(
    "login_lockouts_total",
    "Login attempts rejected because the (email, IP) pair is locked out.",
    namespace=_NAMESPACE,
)
REDIS_FAIL_OPEN = Counter(
    "redis_fail_open_total",
    "Redis calls that failed and were bypassed (the request continued without Redis).",
    ["component"],
    namespace=_NAMESPACE,
)
JOB_RUNS = Counter(
    "job_runs_total",
    "Background job runs by job and result (ok, skipped, error).",
    ["job", "result"],
    namespace=_NAMESPACE,
)
HOLDS_EXPIRED = Counter(
    "holds_expired_total",
    "FLAGGED transfers released by the hold-expiry job.",
    namespace=_NAMESPACE,
)
LEDGER_DISCREPANCIES = Gauge(
    "ledger_discrepancies",
    "Discrepancies found by the last ledger reconciliation (0 = consistent).",
    namespace=_NAMESPACE,
)
ACCOUNT_LOCK_WAIT = Histogram(
    "account_lock_wait_seconds",
    "Time to acquire the ordered row locks on the accounts of a money movement.",
    namespace=_NAMESPACE,
    buckets=(0.001, 0.0025, 0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5),
)
