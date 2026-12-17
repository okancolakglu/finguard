"""FastAPI dependencies: the only place the HTTP layer reaches into app state."""

from collections.abc import AsyncIterator, Callable
from functools import partial
from typing import Annotated

import structlog
from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.clock import Clock, system_clock
from app.core.config import Settings
from app.core.exceptions import InvalidTokenError, PermissionDeniedError
from app.core.resources import AppResources
from app.core.security import decode_access_token
from app.db.migrations import ensure_schema_current
from app.db.session import ping_database
from app.infra.idempotency_store import RedisIdempotencyStore
from app.infra.location_store import RedisLocationStore
from app.infra.redis import ping_redis
from app.models.enums import Role
from app.models.user import User
from app.repositories.unit_of_work import UnitOfWork
from app.schemas.transfer import render_transfer
from app.services.accounts import AccountService
from app.services.auth import AuthService
from app.services.deposit import DepositService
from app.services.fraud.base import FraudEvaluator
from app.services.fraud.registry import build_fraud_engine
from app.services.fraud.signals import LocationSignalCollector
from app.services.fraud_review import FraudReviewService
from app.services.health import HealthService
from app.services.idempotency import IdempotencyGuard
from app.services.ledger_integrity import LedgerIntegrityService
from app.services.transfers import TransferPorts, TransferService
from app.services.users import UserService

# auto_error=False: a missing header goes through our error envelope, not FastAPI's 403.
_bearer = HTTPBearer(auto_error=False)


def get_resources(request: Request) -> AppResources:
    resources: AppResources = request.app.state.resources
    return resources


ResourcesDep = Annotated[AppResources, Depends(get_resources)]


def get_settings(resources: ResourcesDep) -> Settings:
    return resources.settings


SettingsDep = Annotated[Settings, Depends(get_settings)]


async def get_uow(resources: ResourcesDep) -> AsyncIterator[UnitOfWork]:
    """One session per request. Closing it rolls back anything a service did not commit."""
    async with resources.session_factory() as session:
        yield UnitOfWork(session)


UowDep = Annotated[UnitOfWork, Depends(get_uow)]


# ---------------------------------------------------------------- authentication


async def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
    uow: UowDep,
    settings: SettingsDep,
) -> User:
    if credentials is None:
        raise InvalidTokenError("Missing bearer token.")
    user_id = decode_access_token(credentials.credentials, settings)
    # Loaded on every request so deactivation and role changes apply immediately.
    user = await uow.users.get(user_id)
    if user is None or not user.is_active:
        raise InvalidTokenError
    structlog.contextvars.bind_contextvars(user_id=str(user.id))  # cleared per request
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def require_roles(*allowed: Role) -> Callable[[User], User]:
    def dependency(user: CurrentUser) -> User:
        if user.role not in allowed:
            raise PermissionDeniedError
        return user

    return dependency


AdminUser = Annotated[User, Depends(require_roles(Role.ADMIN))]
StaffUser = Annotated[User, Depends(require_roles(Role.ANALYST, Role.ADMIN))]


# ---------------------------------------------------------------- services


def get_auth_service(uow: UowDep, settings: SettingsDep) -> AuthService:
    return AuthService(uow, settings)


def get_user_service(uow: UowDep) -> UserService:
    return UserService(uow)


def get_account_service(uow: UowDep) -> AccountService:
    return AccountService(uow)


def get_deposit_service(uow: UowDep, settings: SettingsDep) -> DepositService:
    return DepositService(uow, settings)


def get_ledger_integrity_service(uow: UowDep) -> LedgerIntegrityService:
    return LedgerIntegrityService(uow)


def get_clock() -> Clock:
    return system_clock  # tests override this to control fraud time windows


ClockDep = Annotated[Clock, Depends(get_clock)]


def get_fraud_evaluator(settings: SettingsDep) -> FraudEvaluator:
    return build_fraud_engine(settings)


def get_location_signals(resources: ResourcesDep) -> LocationSignalCollector:
    return LocationSignalCollector(RedisLocationStore(resources.redis), resources.settings)


def get_idempotency_guard(resources: ResourcesDep) -> IdempotencyGuard:
    return IdempotencyGuard(RedisIdempotencyStore(resources.redis), resources.settings)


def get_transfer_service(  # noqa: PLR0913, PLR0917 - wiring only: one argument per collaborator
    uow: UowDep,
    settings: SettingsDep,
    fraud: Annotated[FraudEvaluator, Depends(get_fraud_evaluator)],
    signals: Annotated[LocationSignalCollector, Depends(get_location_signals)],
    guard: Annotated[IdempotencyGuard, Depends(get_idempotency_guard)],
    clock: ClockDep,
) -> TransferService:
    ports = TransferPorts(fraud, signals, guard, render=render_transfer, clock=clock)
    return TransferService(uow, settings, ports)


def get_fraud_review_service(uow: UowDep, clock: ClockDep) -> FraudReviewService:
    return FraudReviewService(uow, clock)


def get_health_service(resources: ResourcesDep) -> HealthService:
    return HealthService(
        probes={
            "database": partial(ping_database, resources.engine),
            "redis": partial(ping_redis, resources.redis),
            "migrations": partial(ensure_schema_current, resources.engine),
        },
        timeout_seconds=resources.settings.health_check_timeout_seconds,
    )


AuthServiceDep = Annotated[AuthService, Depends(get_auth_service)]
UserServiceDep = Annotated[UserService, Depends(get_user_service)]
AccountServiceDep = Annotated[AccountService, Depends(get_account_service)]
DepositServiceDep = Annotated[DepositService, Depends(get_deposit_service)]
HealthServiceDep = Annotated[HealthService, Depends(get_health_service)]
LedgerIntegrityServiceDep = Annotated[LedgerIntegrityService, Depends(get_ledger_integrity_service)]
TransferServiceDep = Annotated[TransferService, Depends(get_transfer_service)]
FraudReviewServiceDep = Annotated[FraudReviewService, Depends(get_fraud_review_service)]
