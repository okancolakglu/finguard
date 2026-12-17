# Security

## Reporting a vulnerability

Please do not open a public issue. Email the maintainer (address on the GitHub profile)
with a description, the affected version or commit, and steps to reproduce. You will
get an acknowledgement within a few days.

## Threat model

### Assets
- **Money and the ledger:** account balances, held amounts and the append-only ledger.
  Integrity matters most: no lost update, no double spend, no money created or destroyed.
- **Credentials:** password hashes, refresh tokens and the JWT signing key.
- **Personal data:** email addresses, client IPs, device identifiers.
- **Fraud intelligence:** scores, rule details and analyst notes. If customers saw
  them, they could learn to evade the rules.

### Attackers
1. **External, unauthenticated:** credential stuffing, account enumeration, request
   floods, oversized payloads, spoofed client IPs.
2. **Authenticated customer:** accessing other users' accounts or transfers, double
   spending through retries or races, probing the fraud engine, replaying requests
   with modified payloads.
3. **Malicious or careless insider (ANALYST/ADMIN):** approving their own flagged
   transfer, altering history.
4. **Infrastructure failures that an attacker can provoke:** Redis outages, slow
   queries, lock contention.

### Mitigations

| Threat | Mitigation |
|--------|-----------|
| Password guessing, credential stuffing | argon2id hashing; per-IP limits on `/auth` and `/auth/login`; lockout per (email, IP) after repeated failures; NIST-style password policy |
| Account enumeration | One error for unknown email and wrong password; dummy argon2 check for unknown emails; lockout key independent of account existence; 404 (not 403) for other users' resources |
| Stolen refresh token | Tokens stored as SHA-256 hashes; rotation on every use; reuse of a rotated token revokes the whole family |
| Access-token theft | 15-minute lifetime; user reloaded on every request, so deactivation and role changes apply immediately |
| Privilege escalation | Role checks in dependencies; registration always creates USER; role changes are ADMIN-only, cannot target oneself, and are logged |
| Insider self-approval | Four-eyes rule: an analyst cannot review a transfer they initiated; every review needs a note and is audited |
| Double spend, lost updates | `SELECT … FOR UPDATE` on both accounts in id order; balance checks under the lock; DB CHECK constraints (`balance >= 0`, `held_amount <= balance`) |
| Retries moving money twice | Two-layer idempotency; the database unique constraint is the guarantee, Redis only the fast path; payload hash mismatch → 422 |
| History tampering | Ledger and audit log are append-only, enforced by database triggers; reconciliation detects drift and is never auto-fixed |
| Request floods, slow queries | Per-user and per-IP sliding-window limits; body size limit; statement and lock timeouts (503 + Retry-After); bounded connection pool |
| IP spoofing | `X-Forwarded-For` only from configured trusted proxies, read from the right |
| Leaking fraud internals | Scores and rule details only on ANALYST/ADMIN endpoints; customers see the final status |
| Secrets in logs | Structured logging with redaction of password/token/authorization keys; log lines identify users by id, not by email; a test drives a full flow and asserts that no password, token or email appears in the log output |
| Unsafe production config | Startup refuses placeholder/weak secrets, debug mode and debug logging |
| Browser-based attacks | Strict CSP, `nosniff`, frame denial, `no-store`; CORS limited to explicit origins without credentials; HSTS in production |
| Vulnerable dependencies | `pip-audit` over every locked dependency and `bandit` in CI |

### Out of scope
- TLS termination. It belongs to the reverse proxy or load balancer in front of the API.
- Secrets management (vault, KMS, key rotation of the JWT signing key). Secrets come
  from the environment.
- Multi-factor authentication, CAPTCHA and device fingerprinting.
- Distributed attacks on one account from many IPs, beyond per-IP limits and argon2
  cost.
- Encryption at rest and database or Redis network policies. These are deployment
  concerns.
- Payment network integration (card data, PCI DSS): the system moves money between
  internal accounts only.

## Static analysis and dependency scanning

`make audit` runs both tools locally; the CI `security` job runs them on every push.

- **pip-audit** checks every locked dependency (runtime and development, with hashes)
  against the PyPI advisory database. Current result: no known vulnerabilities.
- **bandit** scans `app/` and `scripts/`. Current result: no issues.
- Ruff's `flake8-bandit` rules (`S`) also run with the linter. Two findings are
  suppressed inline, each with a reason:
  - `app/core/security.py` (`S105`): `ACCESS_TOKEN_TYPE = "access"` is the value of a
    JWT claim that distinguishes token kinds, not a secret.
  - `app/schemas/auth.py` (`S105`): `token_type = "bearer"` is the OAuth 2.0 token
    type label required in the token response, not a secret.
