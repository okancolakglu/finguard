"""Health endpoint schemas."""

from typing import Literal

from pydantic import BaseModel

from app.services.health import ComponentStatus


class LivenessResponse(BaseModel):
    status: Literal["alive"] = "alive"


class ReadinessResponse(BaseModel):
    status: Literal["ready", "not_ready"]
    checks: dict[str, ComponentStatus]
