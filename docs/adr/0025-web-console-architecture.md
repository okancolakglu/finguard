# 0025. Web console: a same-origin SPA behind the trusted proxy

- Status: Accepted
- Date: 2026-12-17

## Context
The API needed a browser client for customers, fraud analysts and admins. It had to use
the existing API unchanged, keep CORS disabled, keep per-client rate limits and the
login lockout meaningful behind a proxy, and treat money as exactly as the backend does.

## Decision
- **Stack:** React 18 with TypeScript (strict), Vite, React Router, TanStack Query for
  server state, Tailwind with the design tokens as CSS variables (light and dark are one
  `data-theme` switch), Recharts for the statistics page only (lazy-loaded).
- **Same origin:** nginx (`web/Dockerfile`, unprivileged image, read-only filesystem)
  serves the build and proxies `/api/` to the API. Vite's dev server proxies the same
  path. The browser never makes a cross-origin request, so `CORS_ALLOWED_ORIGINS` stays
  empty. nginx adds a strict CSP and the other security headers to the static files;
  the image contains no source maps.
- **Client address:** nginx replaces `X-Forwarded-For` with its peer address instead of
  appending to it, and the compose network gives nginx a fixed address outside the
  dynamic range. `TRUSTED_PROXIES` names that single address (`/32`), not the whole
  network: on Docker Desktop, calls to the published API port arrive from the network's
  gateway, so trusting the CIDR would let any local caller of `:8000` pick its own
  address. An end-to-end test starts two clients with different addresses and checks
  that the lockout follows each one, and that a forged header is ignored.
- **Contract:** types are generated from `/openapi.json` with openapi-typescript and
  committed; CI regenerates them against the running stack and fails on a diff.
- **Money:** amounts stay decimal strings end to end. Formatting works on the string;
  comparisons use big.js in strict mode, which throws if a JavaScript number reaches it.
  Inputs are validated with the API's own pattern before sending.
- **Retries:** each submission attempt gets one `Idempotency-Key` (a UUID). "Retry"
  resends the identical request with the same key; editing the transfer discards the
  attempt. Retry is offered only for errors where repeating is safe (429, 503, 409 key
  in use, network failure), with a countdown from `Retry-After`.
- **Roles:** routes and navigation follow the role from `GET /users/me`, re-read on
  window focus. The UI only hides what a role cannot use; the API still decides.
  Customers never see scores or rule names: a FLAGGED transfer is "Under review".
- **Demo tools:** a build flag (`VITE_DEMO_TOOLS`) compiles in a panel that sends
  `X-Client-Location` and can answer the next transfer locally with a chosen error
  (marked as simulated, nothing sent). Production builds leave it out.

## Consequences
- One origin means cookies would also be an option later (see ADR 0026), and the API
  needs no browser-specific configuration.
- The fixed proxy address pins a small subnet (`172.30.250.0/24` by default); if it
  collides with another network, `COMPOSE_SUBNET`, `COMPOSE_IP_RANGE` and
  `WEB_PROXY_IP` move it, and `TRUSTED_PROXIES` follows `WEB_PROXY_IP` as a `/32`. Stacks created before this change must be taken
  down once (`docker compose down`, volumes kept) so the network is recreated.
- The API has no "list all accounts" or recipient-name endpoints, so the admin console
  looks accounts up by id and recipients are shown by account id.
