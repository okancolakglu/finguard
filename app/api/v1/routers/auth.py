from typing import Annotated

from fastapi import APIRouter, Depends, Request, status

from app.api.client_ip import client_ip
from app.api.deps import AuthServiceDep, ResourcesDep
from app.api.rate_limit import limit_per_ip
from app.api.v1.responses import error_responses
from app.core.exceptions import InvalidCredentialsError
from app.infra.login_attempt_store import RedisLoginAttemptStore
from app.schemas.auth import LoginRequest, RefreshRequest, RegisterRequest, TokenResponse
from app.schemas.user import UserResponse
from app.services.auth import IssuedTokens
from app.services.login_throttle import LoginThrottle
from app.services.rate_limit import RateLimitPolicy

router = APIRouter(prefix="/auth", tags=["auth"])


def get_login_throttle(resources: ResourcesDep) -> LoginThrottle:
    return LoginThrottle(RedisLoginAttemptStore(resources.redis), resources.settings)


LoginThrottleDep = Annotated[LoginThrottle, Depends(get_login_throttle)]


def _token_response(tokens: IssuedTokens) -> TokenResponse:
    return TokenResponse(
        access_token=tokens.access_token,
        refresh_token=tokens.refresh_token,
        expires_in=tokens.expires_in,
    )


@router.post(
    "/register",
    status_code=status.HTTP_201_CREATED,
    summary="Create a USER account holder",
    description="Passwords must be 12 to 128 characters long and must not be a common "
    "password, a sequence, use fewer than 4 distinct characters or contain the email's "
    "local part.",
    responses=error_responses(409, 422),
)
async def register(body: RegisterRequest, service: AuthServiceDep) -> UserResponse:
    user = await service.register(body.email, body.password)
    return UserResponse.model_validate(user)


@router.post(
    "/login",
    summary="Exchange email and password for an access and a refresh token",
    description="Unknown email and wrong password give the same 401. After repeated "
    "failures for one email from one IP address, login answers 429 until Retry-After.",
    responses=error_responses(401, 422),
    dependencies=[Depends(limit_per_ip(RateLimitPolicy.LOGIN))],
)
async def login(
    body: LoginRequest, request: Request, service: AuthServiceDep, throttle: LoginThrottleDep
) -> TokenResponse:
    # Lockout state lives in Redis and is checked and updated outside the service's
    # database transaction.
    ip = str(client_ip(request) or "unknown")
    await throttle.ensure_allowed(body.email, ip)
    try:
        tokens = await service.login(body.email, body.password)
    except InvalidCredentialsError:
        await throttle.record_failure(body.email, ip)
        raise
    await throttle.clear(body.email, ip)
    return _token_response(tokens)


@router.post(
    "/refresh",
    summary="Rotate the refresh token",
    description="Returns a new token pair and invalidates the presented refresh token. "
    "Presenting a refresh token a second time revokes its whole family (all sessions "
    "descended from the same login).",
    responses=error_responses(401, 422),
)
async def refresh(body: RefreshRequest, service: AuthServiceDep) -> TokenResponse:
    return _token_response(await service.refresh(body.refresh_token))


@router.post(
    "/logout",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Revoke a refresh token's family",
    responses=error_responses(422),
)
async def logout(body: RefreshRequest, service: AuthServiceDep) -> None:
    await service.logout(body.refresh_token)
