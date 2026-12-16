# 0007. Authentication: short-lived JWTs and rotating opaque refresh tokens

- Status: Accepted
- Date: 2026-12-16

## Context
API clients need a session that survives longer than a single request. A stolen
credential must be short-lived, and a stolen long-lived credential must be detectable
and revocable.

## Decision
- **Passwords**: argon2id (RFC 9106 low-memory profile), hashed in a worker thread so
  the event loop is not blocked. The policy is 12–128 characters with no composition
  rules (NIST SP 800-63B). Hashes are upgraded on login when the parameters change.
  A login for an unknown email still runs a dummy verification, so the response time
  does not reveal whether the account exists. Both cases return the same error.
- **Access token**: an HS256 JWT valid for 15 minutes.
  - `iss`, `aud`, `exp`, `nbf`, `iat`, `jti`, `sub` and `type=access` are all required.
  - The accepted algorithm list is fixed in configuration and never read from the
    token header. This blocks `alg=none` and algorithm-confusion attacks.
- **Refresh token**: 384 random bits, opaque, valid for 7 days. Only its SHA-256 digest
  is stored. A fast hash is safe because the input is not guessable, and a
  deterministic digest makes the token indexable.
- **Rotation**: every refresh revokes the presented token, issues a successor in the
  same `family_id`, and links them through `replaced_by_id`. The token row is read
  with `SELECT … FOR UPDATE`, so concurrent refreshes of one token are serialized.
- **Reuse detection**: presenting a token that already has a successor revokes the
  whole family and returns 401 `refresh_token_reused`. The revocation is committed
  before the error is raised.
- **Logout** revokes the family. Unknown tokens are accepted silently, so logout is
  idempotent.
- Tokens travel in the JSON body, not in cookies. Clients are API consumers and mobile
  apps, so we avoid CSRF handling.

## Consequences
- A leaked access token is useful for at most 15 minutes. A leaked refresh token is
  detected the first time both parties use it, and the family is revoked.
- Strict reuse detection means a client that retries a refresh after a network
  failure gets logged out. We accept this; a short grace window could be added later.
- HS256 uses one shared key. If another service ever needs to verify tokens, we move
  to RS256/EdDSA with key rotation (`kid`).
