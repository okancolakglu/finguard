import uuid

from fastapi import APIRouter

from app.api.deps import AdminUser, CurrentUser, UserServiceDep
from app.api.v1.responses import error_responses
from app.schemas.user import RoleUpdateRequest, UserResponse

router = APIRouter(prefix="/users", tags=["users"])


@router.get("/me", summary="The authenticated user", responses=error_responses(401))
async def read_me(user: CurrentUser) -> UserResponse:
    return UserResponse.model_validate(user)


@router.patch(
    "/{user_id}/role",
    summary="Change a user's role (ADMIN)",
    responses=error_responses(401, 403, 404, 422),
)
async def change_role(
    user_id: uuid.UUID, body: RoleUpdateRequest, admin: AdminUser, service: UserServiceDep
) -> UserResponse:
    user = await service.change_role(admin, user_id, body.role)
    return UserResponse.model_validate(user)
