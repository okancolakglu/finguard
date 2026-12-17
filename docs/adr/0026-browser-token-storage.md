# 0026. Browser token storage: access token in memory, refresh token in sessionStorage

- Status: Accepted
- Date: 2026-12-17

## Context
The API issues a 15-minute access token and a rotating refresh token in the response
body (ADR 0007). The web console has to keep a session across page reloads without
changing the API, and it has to cope with rotation: every refresh invalidates the
previous refresh token, and reusing an old one revokes the whole token family.

## Decision
- The **access token** is held in a module variable only. It is gone on reload and is
  never written to storage.
- The **refresh token** is kept in `sessionStorage`. It survives a reload of the tab,
  dies when the tab closes, and is not shared with other tabs.
- On reload the app exchanges the refresh token for a new pair before rendering
  protected routes.
- A request that gets `401` triggers one refresh and is retried once. Concurrent `401`s
  share a single in-flight refresh: two parallel refreshes would present the same token
  twice, which the server treats as reuse.
- A refresh that answers `401` (expired, revoked or reused) ends the session: tokens are
  cleared, the query cache is dropped and a "session expired" dialog explains that
  nothing was sent. Network errors keep the session.
- Sign-out calls `POST /auth/logout` to revoke the family, then clears local state even
  if that call fails.

## Consequences
- **XSS trade-off.** Script running in the page can read `sessionStorage`, so an XSS
  flaw would expose the refresh token (and, while it runs, the access token in memory).
  Mitigations: a strict CSP (`script-src 'self'`, no inline scripts, no third-party
  origins), React's escaping, no `dangerouslySetInnerHTML`, short access-token life,
  rotation with reuse detection (a stolen token used after the real client refreshes
  revokes the family), and `sessionStorage` instead of `localStorage` to limit the
  token's lifetime and reach.
- The stronger option is an `HttpOnly`, `SameSite=Strict` cookie set by the server for
  the refresh endpoint only. It needs API changes (cookie issuance, CSRF protection on
  refresh and logout), so it is left as future work; the same-origin setup of ADR 0025
  already allows it.
- Each tab has its own session; opening the console in a new tab requires signing in.
