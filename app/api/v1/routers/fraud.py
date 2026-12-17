"""Analyst endpoints: alert triage and the review of FLAGGED transfers (ANALYST/ADMIN)."""

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.api.deps import FraudReviewServiceDep, StaffUser, require_roles
from app.api.v1.responses import error_responses
from app.models.enums import AlertReviewStatus, Role
from app.repositories.fraud import AlertFilter
from app.schemas.fraud import (
    FraudAlertDetailResponse,
    FraudAlertPageResponse,
    FraudAlertResponse,
    FraudStatsResponse,
    ReviewRequest,
    ReviewResponse,
    StaffTransferResponse,
    rule_results_of,
)
from app.schemas.pagination import TimeKey, decode_time_cursor, encode_time_cursor
from app.services.fraud_review import ReviewDecision, ReviewResult

router = APIRouter(
    prefix="/fraud",
    tags=["fraud"],
    dependencies=[Depends(require_roles(Role.ANALYST, Role.ADMIN))],
    responses=error_responses(401, 403),
)

CreatedFrom = Annotated[datetime | None, Query(alias="from", description="Inclusive")]
CreatedTo = Annotated[datetime | None, Query(alias="to", description="Exclusive")]


@router.get("/alerts", summary="Fraud alerts, newest first", responses=error_responses(422))
async def list_alerts(  # noqa: PLR0913, PLR0917 - one parameter per documented query filter
    service: FraudReviewServiceDep,
    review_status: AlertReviewStatus | None = None,
    rule_code: Annotated[str | None, Query(max_length=64)] = None,
    created_from: CreatedFrom = None,
    created_to: CreatedTo = None,
    cursor: Annotated[str | None, Query(max_length=200)] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> FraudAlertPageResponse:
    after = decode_time_cursor(cursor) if cursor is not None else None
    page = await service.list_alerts(
        AlertFilter(review_status, rule_code, created_from, created_to),
        (after.created_at, after.id) if after else None,
        limit,
    )
    return FraudAlertPageResponse(
        items=[FraudAlertResponse.model_validate(alert) for alert in page.items],
        next_cursor=encode_time_cursor(TimeKey(*page.next_after)) if page.next_after else None,
    )


@router.get(
    "/alerts/{alert_id}",
    summary="An alert with the full rule breakdown of its transfer",
    responses=error_responses(404, 422),
)
async def get_alert(
    alert_id: uuid.UUID, service: FraudReviewServiceDep
) -> FraudAlertDetailResponse:
    detail = await service.get_alert(alert_id)
    return FraudAlertDetailResponse(
        alert=FraudAlertResponse.model_validate(detail.alert),
        transaction=StaffTransferResponse.model_validate(detail.transaction),
        rule_results=rule_results_of(detail.transaction.fraud_evaluation),
        related_alerts=[FraudAlertResponse.model_validate(a) for a in detail.related_alerts],
    )


def _review_response(result: ReviewResult) -> ReviewResponse:
    return ReviewResponse(
        transaction=StaffTransferResponse.model_validate(result.transaction),
        alerts=[FraudAlertResponse.model_validate(alert) for alert in result.alerts],
        already_reviewed=result.already_reviewed,
    )


@router.post(
    "/transactions/{transaction_id}/approve",
    summary="Approve a FLAGGED transfer: the held funds move",
    responses=error_responses(404, 409, 422),
)
async def approve(
    transaction_id: uuid.UUID,
    body: ReviewRequest,
    reviewer: StaffUser,
    service: FraudReviewServiceDep,
) -> ReviewResponse:
    result = await service.review(reviewer, transaction_id, ReviewDecision.APPROVE, body.note)
    return _review_response(result)


@router.post(
    "/transactions/{transaction_id}/reject",
    summary="Reject a FLAGGED transfer: the hold is released, nothing moves",
    responses=error_responses(404, 409, 422),
)
async def reject(
    transaction_id: uuid.UUID,
    body: ReviewRequest,
    reviewer: StaffUser,
    service: FraudReviewServiceDep,
) -> ReviewResponse:
    result = await service.review(reviewer, transaction_id, ReviewDecision.REJECT, body.note)
    return _review_response(result)


@router.get(
    "/stats",
    summary="Decision, rule and review counts over a date range",
    responses=error_responses(422),
)
async def stats(
    service: FraudReviewServiceDep,
    created_from: CreatedFrom = None,
    created_to: CreatedTo = None,
) -> FraudStatsResponse:
    start, end, counts = await service.stats(created_from, created_to)
    return FraudStatsResponse(
        created_from=start,
        created_to=end,
        by_decision=counts.by_decision,
        by_rule=counts.by_rule,
        by_review_status=counts.by_review_status,
    )
