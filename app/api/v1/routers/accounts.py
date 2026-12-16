import uuid
from typing import Annotated

from fastapi import APIRouter, Query, status

from app.api.deps import AccountServiceDep, CurrentUser
from app.api.v1.responses import error_responses
from app.schemas.account import AccountCreateRequest, AccountResponse
from app.schemas.ledger import LedgerEntryResponse, LedgerPageResponse
from app.schemas.pagination import decode_cursor, encode_cursor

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


@router.get(
    "/{account_id}/ledger",
    summary="Ledger entries of an account, newest first (keyset pagination)",
    responses=error_responses(401, 404, 422),
)
async def get_ledger(
    account_id: uuid.UUID,
    user: CurrentUser,
    service: AccountServiceDep,
    cursor: Annotated[str | None, Query(max_length=200)] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> LedgerPageResponse:
    before_seq = decode_cursor(cursor) if cursor is not None else None
    page = await service.get_ledger(user, account_id, before_seq, limit)
    return LedgerPageResponse(
        items=[LedgerEntryResponse.model_validate(entry) for entry in page.entries],
        next_cursor=encode_cursor(page.next_before_seq) if page.next_before_seq else None,
    )
