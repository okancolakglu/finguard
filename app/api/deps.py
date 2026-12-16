"""FastAPI dependencies: the only place the HTTP layer reaches into app state."""

from functools import partial
from typing import Annotated

from fastapi import Depends, Request

from app.core.resources import AppResources
from app.db.session import ping_database
from app.infra.redis import ping_redis
from app.services.health import HealthService


def get_resources(request: Request) -> AppResources:
    resources: AppResources = request.app.state.resources
    return resources


ResourcesDep = Annotated[AppResources, Depends(get_resources)]


def get_health_service(resources: ResourcesDep) -> HealthService:
    return HealthService(
        probes={
            "database": partial(ping_database, resources.engine),
            "redis": partial(ping_redis, resources.redis),
        },
        timeout_seconds=resources.settings.health_check_timeout_seconds,
    )
