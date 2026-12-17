# 0021. HTTP hardening, trusted proxies and login lockout

- Status: Accepted
- Date: 2026-12-17

## Context
The API handles money and credentials. Beyond authentication and authorization it
needs defences against credential stuffing, oversized payloads, spoofed client
addresses, browser-based misuse and unsafe production configuration.

## Decision
- **Client address:** `X-Forwarded-For` is honoured only when the direct peer is in
  `TRUSTED_PROXIES`, and the chain is read from the right: the first address that is
  not a trusted proxy is the client. Uvicorn's own proxy handling is disabled
  (`--no-proxy-headers`), so exactly one component decides the client IP. Rate limits,
  the lockout and fraud signals all use it.
- **Login lockout:** after `LOGIN_LOCKOUT_THRESHOLD` failures for one email from one
  IP, further attempts for that pair get 429 `too_many_login_attempts` with
  `Retry-After` until the window (counted from the first failure) ends. A successful
  login clears the counter. The Redis key is `sha256(email|ip)`: no address or email
  in clear text, and the key does not depend on whether the account exists, so a
  lockout reveals nothing about registered emails. Unknown emails still run a dummy
  argon2 check, so failures take similar time. Fails open if Redis is unavailable.
- **Password policy (NIST SP 800-63B):** 12–128 characters, an embedded list of common
  long passwords, no repetitive or sequential strings, and not containing the name
  part of the email. No composition rules. Checked at registration only.
- **Headers:** `nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, a
  `default-src 'none'` CSP and `Cache-Control: no-store` on API responses; HSTS in
  production.
- **CORS:** only explicit origins from `CORS_ALLOWED_ORIGINS`, never `*`, no
  credentials (bearer tokens, no cookies).
- **Body size:** `MAX_REQUEST_BODY_BYTES` (64 KiB), enforced on the declared length and
  on streamed bytes, answered with 413 in the standard error envelope.
- **Startup checks:** with `ENVIRONMENT=production` the app refuses to start with a
  placeholder or low-entropy JWT secret, a placeholder database password, `DEBUG=true`
  or `LOG_LEVEL=DEBUG`. The error names the setting, never its value.

## Consequences
- Lockout per (email, IP) stops a single source from guessing one account, but not a
  distributed attack against one account from many IPs; per-IP login limits and
  argon2 cost slow that down. A per-account soft limit with CAPTCHA or step-up
  authentication would be the next step.
- The embedded password list is small; checking against a breach corpus (for example
  a k-anonymity range API) would catch far more.
- A wrong `TRUSTED_PROXIES` value either lets clients spoof their IP (too broad) or
  collapses every client into the proxy address (missing). It is documented in
  `.env.example`.
