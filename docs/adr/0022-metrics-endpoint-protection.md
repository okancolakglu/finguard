# 0022. Prometheus metrics behind a static bearer token

- Status: Accepted
- Date: 2026-12-17

## Context
The API exposes operational metrics (request rates and latencies, transfer outcomes,
fraud decisions per rule, rule errors, rate-limit rejections, lockouts, lock-wait
times). They reveal traffic patterns and fraud-rule behaviour, so `/metrics` must not be
public. The usual options are to put it on a separate port, protect it with the API's
own authentication (ADMIN JWT), or protect it with a static token.

## Decision
- `GET /metrics` requires `Authorization: Bearer <METRICS_TOKEN>`, compared in
  constant time. If `METRICS_TOKEN` is unset the endpoint returns 404, so it is off by
  default. In production a weak or placeholder token stops the app from starting.
- Not ADMIN JWT: a Prometheus scraper cannot log in and rotate 15-minute access
  tokens, and a long-lived admin token would be a much more powerful secret than a
  read-only metrics token.
- Labels are bounded sets only: the route template (`/api/v1/transfers/{transfer_id}`,
  or `unmatched`), method, status code, enum values and rule codes. Ids, users and
  free text never become labels.
- Metrics are recorded after the database commit, so rolled-back attempts are not
  counted as transfers.

## Consequences
- The token must be distributed to the scraper (Prometheus supports
  `authorization.credentials_file`). Rotating it means updating both sides.
- Each API process has its own counters; Prometheus aggregates across replicas.
- The background worker serves its own `/metrics` with the same token, on the internal
  network only (ADR-0024).
