# 0008. Authorization: role-based access, user loaded per request

- Status: Accepted
- Date: 2026-12-16

## Context
There are three roles: USER, ANALYST and ADMIN. Role changes and account deactivation
must take effect immediately, and users must not be able to discover other users'
resources.

## Decision
- The access token carries only the user id. `get_current_user` loads the user by
  primary key on every request and rejects inactive users. The role is never trusted
  from the token.
- Route-level checks use the `require_roles(...)` dependency (for example
  `AdminUser`). Resource-level checks, such as "is this my account?", live in the
  services.
- USER can access only their own accounts. ANALYST and ADMIN can read any account,
  for fraud review and support. Only ADMIN can change roles or freeze accounts.
- Another user's resource returns **404**, not 403, so an attacker cannot probe
  whether an id exists.
- Registration always creates a USER. The first ADMIN is created out of band with
  `python -m app.cli create-admin`; the password comes from an environment variable
  or a prompt, never from argv.
- An admin cannot change their own role. This prevents the last admin from locking
  everyone out by accident.

## Consequences
- One indexed primary-key lookup per authenticated request. It can be cached later
  if profiling shows it matters.
- Revocation is effectively instant, with no token blacklist.
