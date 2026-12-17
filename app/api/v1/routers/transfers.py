import uuid
from ipaddress import IPv4Address, IPv6Address, ip_address
from typing import Annotated, Final

from fastapi import APIRouter, Depends, Header, Query, Request, status
from fastapi.responses import JSONResponse

from app.api.deps import CurrentUser, TransferServiceDep
from app.api.v1.responses import error_responses
from app.models.enums import TransactionStatus
from app.schemas.pagination import TimeKey, decode_time_cursor, encode_time_cursor
from app.schemas.transfer import TransferPageResponse, TransferRequest, TransferResponse
from app.services.transfers import ClientContext, TransferCommand

router = APIRouter(prefix="/transfers", tags=["transfers"])

REPLAYED_HEADER: Final = "Idempotent-Replayed"
_VISIBLE_ASCII: Final = r"^[\x21-\x7E]+$"  # no spaces or control characters

IdempotencyKey = Annotated[
    str,
    Header(
        alias="Idempotency-Key",
        min_length=8,
        max_length=255,
        pattern=_VISIBLE_ASCII,
        description="Client-chosen unique key; retries with the same key never move money twice.",
    ),
]
ClientLocation = Annotated[
    str | None,
    Header(alias="X-Client-Location", pattern=r"^[A-Z]{2}$", description="ISO 3166-1 alpha-2"),
]
DeviceId = Annotated[
    str | None, Header(alias="X-Device-Id", min_length=1, max_length=128, pattern=_VISIBLE_ASCII)
]


def _client_ip(request: Request) -> IPv4Address | IPv6Address | None:
    # Behind a reverse proxy, run uvicorn with --proxy-headers so this is the real client.
    if request.client is None:
        return None
    try:
        return ip_address(request.client.host)
    except ValueError:
        return None


def client_context(
    request: Request, location: ClientLocation = None, device_id: DeviceId = None
) -> ClientContext:
    """Fraud signals about the caller; not part of the idempotency fingerprint."""
    return ClientContext(
        location_country=location, ip_address=_client_ip(request), device_id=device_id
    )


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    response_model=TransferResponse,
    summary="Transfer money between accounts (idempotent)",
    responses=error_responses(401, 404, 409, 422),
)
async def create_transfer(
    body: TransferRequest,
    user: CurrentUser,
    service: TransferServiceDep,
    idempotency_key: IdempotencyKey,
    context: Annotated[ClientContext, Depends(client_context)],
) -> JSONResponse:
    outcome = await service.create_transfer(
        user,
        TransferCommand(
            idempotency_key=idempotency_key,
            source_account_id=body.source_account_id,
            destination_account_id=body.destination_account_id,
            amount=body.amount,
            description=body.description,
            context=context,
        ),
    )
    # The stored body is sent as-is, so a replay is byte-for-byte the first response.
    return JSONResponse(
        content=outcome.response.body,
        status_code=outcome.response.status_code,
        headers={REPLAYED_HEADER: "true"} if outcome.replayed else None,
    )


@router.get(
    "",
    summary="My transfers, newest first (keyset pagination)",
    responses=error_responses(401, 422),
)
async def list_transfers(
    user: CurrentUser,
    service: TransferServiceDep,
    status_filter: Annotated[TransactionStatus | None, Query(alias="status")] = None,
    cursor: Annotated[str | None, Query(max_length=200)] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> TransferPageResponse:
    after = decode_time_cursor(cursor) if cursor is not None else None
    page = await service.list_transfers(
        user,
        status=status_filter,
        after=(after.created_at, after.id) if after else None,
        limit=limit,
    )
    return TransferPageResponse(
        items=[TransferResponse.model_validate(item) for item in page.items],
        next_cursor=encode_time_cursor(TimeKey(*page.next_after)) if page.next_after else None,
    )


@router.get(
    "/{transfer_id}",
    summary="Get a transfer (initiator, ANALYST or ADMIN)",
    responses=error_responses(401, 404),
)
async def get_transfer(
    transfer_id: uuid.UUID, user: CurrentUser, service: TransferServiceDep
) -> TransferResponse:
    return TransferResponse.model_validate(await service.get_transfer(user, transfer_id))
