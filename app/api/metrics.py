"""Prometheus scrape endpoint, protected by a static bearer token (ADR-0022)."""

import hmac
from typing import Annotated

from fastapi import APIRouter, Depends, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from starlette.exceptions import HTTPException

from app.api.deps import SettingsDep
from app.core.exceptions import InvalidTokenError

router = APIRouter(include_in_schema=False)
_bearer = HTTPBearer(auto_error=False)


def require_metrics_token(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
    settings: SettingsDep,
) -> None:
    if settings.metrics_token is None:
        raise HTTPException(status_code=404, detail="Not Found")  # endpoint disabled
    expected = settings.metrics_token.get_secret_value().encode()
    presented = credentials.credentials.encode() if credentials else b""
    if not hmac.compare_digest(presented, expected):
        raise InvalidTokenError("Missing or invalid metrics token.")


@router.get("/metrics", dependencies=[Depends(require_metrics_token)])
def scrape() -> Response:
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
