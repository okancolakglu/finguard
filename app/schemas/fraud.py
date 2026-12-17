"""Staff-only fraud views. Never returned to the transfer initiator (ADR-0015)."""

import uuid
from datetime import datetime
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field, IPvAnyAddress

from app.models.enums import AlertReviewStatus, FraudOutcome
from app.schemas.transfer import TransferResponse


class RuleResultResponse(BaseModel):
    code: str
    triggered: bool
    score: int
    details: dict[str, Any]


class StaffTransferResponse(TransferResponse):
    initiated_by: uuid.UUID
    fraud_score: int
    fraud_decision: FraudOutcome | None
    failure_reason: str | None
    location_country: str | None
    ip_address: IPvAnyAddress | None
    device_id: str | None


class FraudAlertResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    transaction_id: uuid.UUID
    rule_code: str
    score: int
    details: dict[str, Any]
    review_status: AlertReviewStatus
    reviewed_by: uuid.UUID | None
    reviewed_at: datetime | None
    review_note: str | None
    created_at: datetime


class FraudAlertPageResponse(BaseModel):
    items: list[FraudAlertResponse]
    next_cursor: str | None


class FraudAlertDetailResponse(BaseModel):
    alert: FraudAlertResponse
    transaction: StaffTransferResponse
    rule_results: list[RuleResultResponse]  # every rule, including misses and failures
    related_alerts: list[FraudAlertResponse]


class ReviewRequest(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={"examples": [{"note": "Customer confirmed the payment by phone."}]},
    )

    note: Annotated[str, Field(min_length=1, max_length=500)]


class ReviewResponse(BaseModel):
    transaction: StaffTransferResponse
    alerts: list[FraudAlertResponse]
    already_reviewed: bool


class FraudStatsResponse(BaseModel):
    created_from: datetime
    created_to: datetime
    by_decision: dict[str, int]
    by_rule: dict[str, int]
    by_review_status: dict[str, int]


def rule_results_of(evaluation: dict[str, Any] | None) -> list[RuleResultResponse]:
    rules = (evaluation or {}).get("rules", [])
    return [RuleResultResponse.model_validate(rule) for rule in rules]
