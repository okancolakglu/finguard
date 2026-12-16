"""Back-office endpoints. Every route here requires the ADMIN role."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status

from app.api.deps import (
    AccountServiceDep,
    AdminUser,
    DepositServiceDep,
    LedgerIntegrityServiceDep,
    require_roles,
)
from app.api.v1.responses import error_responses
from app.models.enums import Role
from app.schemas.account import AccountResponse, AccountStatusUpdateRequest
from app.schemas.ledger import DiscrepancyResponse, LedgerVerificationResponse
from app.schemas.transaction import DepositRequest, DepositResponse, TransactionResponse

router = APIRouter(
    prefix="/admin",
    tags=["admin"],
    # Router-level guard: a new endpoint cannot forget the role check.
    dependencies=[Depends(require_roles(Role.ADMIN))],
    responses=error_responses(401, 403),
)


@router.patch(
    "/accounts/{account_id}/status",
    summary="Freeze or unfreeze an account",
    responses=error_responses(404, 422),
)
async def set_account_status(
    account_id: uuid.UUID,
    body: AccountStatusUpdateRequest,
    admin: AdminUser,
    service: AccountServiceDep,
) -> AccountResponse:
    account = await service.set_status(admin, account_id, body.status)
    return AccountResponse.model_validate(account)


@router.post(
    "/accounts/{account_id}/deposit",
    status_code=status.HTTP_201_CREATED,
    summary="Simulated top-up from the treasury",
    responses=error_responses(404, 422),
)
async def deposit(
    account_id: uuid.UUID, body: DepositRequest, admin: AdminUser, service: DepositServiceDep
) -> DepositResponse:
    result = await service.deposit(admin, account_id, body.amount, body.reference)
    return DepositResponse(
        transaction=TransactionResponse.model_validate(result.transaction),
        account=AccountResponse.model_validate(result.account),
    )


@router.get(
    "/ledger/verify",
    summary="Reconcile balances against the ledger (empty list = healthy)",
)
async def verify_ledger(
    service: LedgerIntegrityServiceDep,
    account_id: Annotated[uuid.UUID | None, Query(description="Limit to one account")] = None,
) -> LedgerVerificationResponse:
    if account_id is None:
        discrepancies = await service.verify_all()
    else:
        discrepancies = await service.verify_account(account_id)
    return LedgerVerificationResponse(
        healthy=not discrepancies,
        discrepancies=[DiscrepancyResponse.model_validate(d) for d in discrepancies],
    )
