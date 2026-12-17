"""Worker entry point: ``python -m app.worker``.

Runs the periodic jobs and serves ``/metrics`` (token-protected) and ``/health/live``
on WORKER_METRICS_PORT, meant for the internal network only.
"""

import asyncio

import structlog
import uvicorn
from fastapi import FastAPI

from app.api import metrics as metrics_api
from app.api.errors import register_exception_handlers
from app.core.clock import system_clock
from app.core.config import Settings, get_settings
from app.core.logging import configure_logging
from app.core.resources import AppResources
from app.core.startup_checks import ensure_safe_to_start
from app.middleware.request_context import RequestContextMiddleware
from app.schemas.health import LivenessResponse
from app.worker.jobs import Job
from app.worker.jobs.hold_expiry import HoldExpiryJob
from app.worker.jobs.reconciliation import ReconciliationJob
from app.worker.runner import run_forever

logger = structlog.get_logger(__name__)


def worker_settings(settings: Settings) -> Settings:
    return settings.model_copy(
        update={"db_statement_timeout_ms": settings.worker_statement_timeout_ms}
    )


def create_worker_app(resources: AppResources) -> FastAPI:
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.state.resources = resources
    app.state.settings = resources.settings
    register_exception_handlers(app)  # same error envelope as the API
    app.add_middleware(RequestContextMiddleware)
    app.include_router(metrics_api.router)

    @app.get("/health/live")
    async def liveness() -> LivenessResponse:
        return LivenessResponse()

    return app


async def main() -> None:
    settings = worker_settings(get_settings())
    ensure_safe_to_start(settings)
    configure_logging(level=settings.log_level, json_output=settings.log_json)
    resources = AppResources.build(settings)
    jobs: list[tuple[Job, int]] = [
        (
            HoldExpiryJob(resources.engine, resources.session_factory, settings),
            settings.hold_expiry_interval_seconds,
        ),
        (
            ReconciliationJob(resources.engine, resources.session_factory),
            settings.reconciliation_interval_seconds,
        ),
    ]
    server = uvicorn.Server(
        uvicorn.Config(
            create_worker_app(resources),
            # All interfaces of the container, so Prometheus can scrape it on the compose
            # network; the port is never published to the host.
            host="0.0.0.0",  # noqa: S104  # nosec B104
            port=settings.worker_metrics_port,
            log_config=None,
            access_log=False,
        )
    )
    loops = [asyncio.create_task(run_forever(job, every, system_clock)) for job, every in jobs]
    logger.info("worker_started", jobs=[job.name for job, _ in jobs])
    try:
        await server.serve()  # returns on SIGTERM/SIGINT
    except asyncio.CancelledError:
        # A cancelled serve() skips uvicorn's own shutdown: close the listening sockets.
        for listener in getattr(server, "servers", []):
            listener.close()
        raise
    finally:
        for loop in loops:
            loop.cancel()
        await asyncio.gather(*loops, return_exceptions=True)
        await resources.close()
        logger.info("worker_stopped")


if __name__ == "__main__":
    asyncio.run(main())
