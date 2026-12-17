from fastapi import APIRouter, Depends, status

from app.api.deps import AuthServiceDep
from app.api.rate_limit import limit_per_ip
from app.api.v1.responses import error_responses
from app.schemas.auth import LoginRequest, RefreshRequest, RegisterRequest, TokenResponse
from app.schemas.user import UserResponse
from app.services.auth import IssuedTokens
from app.services.rate_limit import RateLimitPolicy

router = APIRouter(prefix="/auth", tags=["auth"])


def _token_response(tokens: IssuedTokens) -> TokenResponse:
    return TokenResponse(
        access_token=tokens.access_token,
        refresh_token=tokens.refresh_token,
        expires_in=tokens.expires_in,
    )


@router.post(
    "/register",
    status_code=status.HTTP_201_CREATED,
    responses=error_responses(409, 422),
)
async def register(body: RegisterRequest, service: AuthServiceDep) -> UserResponse:
    user = await service.register(body.email, body.password)
    return UserResponse.model_validate(user)


@router.post(
    "/login",
    responses=error_responses(401, 422, 429),
    dependencies=[Depends(limit_per_ip(RateLimitPolicy.LOGIN))],
)
async def login(body: LoginRequest, service: AuthServiceDep) -> TokenResponse:
    return _token_response(await service.login(body.email, body.password))


@router.post("/refresh", responses=error_responses(401, 422))
async def refresh(body: RefreshRequest, service: AuthServiceDep) -> TokenResponse:
    return _token_response(await service.refresh(body.refresh_token))


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT, responses=error_responses(422))
async def logout(body: RefreshRequest, service: AuthServiceDep) -> None:
    await service.logout(body.refresh_token)
