"""Aggregates all v1 routers under the /api/v1 prefix."""

from fastapi import APIRouter

from app.api.v1.routers import accounts, admin, auth, fraud, health, transfers, users

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(users.router)
api_router.include_router(accounts.router)
api_router.include_router(transfers.router)
api_router.include_router(fraud.router)
api_router.include_router(admin.router)
