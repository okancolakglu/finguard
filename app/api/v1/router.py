"""Aggregates all v1 routers under the /api/v1 prefix.

Rate limits are attached here: per client IP for /auth, per user for every
authenticated router. Route-specific, stricter limits live on the route itself.
"""

from fastapi import APIRouter, Depends

from app.api.rate_limit import limit_per_ip, limit_per_user
from app.api.v1.responses import error_responses
from app.api.v1.routers import accounts, admin, auth, fraud, health, transfers, users
from app.services.rate_limit import RateLimitPolicy

_per_ip = [Depends(limit_per_ip(RateLimitPolicy.AUTH))]
_per_user = [Depends(limit_per_user(RateLimitPolicy.API))]

# Every rate-limited route can answer 429; every database-backed one can answer 503.
_limited = error_responses(429, 503)

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(health.router)
api_router.include_router(auth.router, dependencies=_per_ip, responses=_limited)
for authenticated in (users, accounts, transfers, fraud, admin):
    api_router.include_router(authenticated.router, dependencies=_per_user, responses=_limited)
