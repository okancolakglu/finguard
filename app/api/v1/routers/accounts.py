import uuid

from fastapi import APIRouter, status

from app.api.deps import AccountServiceDep, AdminUser, CurrentUser
from app.api.v1.responses import error_responses
from app.schemas.account import AccountCreateRequest, AccountResponse, AccountStatusUpdateRequest

router = APIRouter(prefix="/accounts", tags=["accounts"])


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    summary="Open an account in a currency",
    responses=error_responses(401, 409, 422),
)
async def open_account(
    body: AccountCreateRequest, user: CurrentUser, service: AccountServiceDep
) -> AccountResponse:
    account = await service.open_account(user, body.currency)
    return AccountResponse.model_validate(account)


@router.get("", summary="List my accounts", responses=error_responses(401))
async def list_accounts(user: CurrentUser, service: AccountServiceDep) -> list[AccountResponse]:
    accounts = await service.list_accounts(user)
    return [AccountResponse.model_validate(account) for account in accounts]


@router.get(
    "/{account_id}",
    summary="Get an account (owner, ANALYST or ADMIN)",
    responses=error_responses(401, 404),
)
async def get_account(
    account_id: uuid.UUID, user: CurrentUser, service: AccountServiceDep
) -> AccountResponse:
    return AccountResponse.model_validate(await service.get_account(user, account_id))


@router.patch(
    "/{account_id}/status",
    summary="Freeze or unfreeze an account (ADMIN)",
    responses=error_responses(401, 403, 404, 422),
)
async def set_account_status(
    account_id: uuid.UUID,
    body: AccountStatusUpdateRequest,
    admin: AdminUser,
    service: AccountServiceDep,
) -> AccountResponse:
    account = await service.set_status(admin, account_id, body.status)
    return AccountResponse.model_validate(account)
