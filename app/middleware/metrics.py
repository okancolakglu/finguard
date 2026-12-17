"""HTTP request metrics labelled by route template (bounded cardinality)."""

import time

from starlette.routing import BaseRoute
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core import metrics

UNMATCHED_ROUTE = "unmatched"


def route_template(scope: Scope) -> str:
    """``/api/v1/transfers/{transfer_id}``, never the concrete path with its ids.

    The matched route knows its template relative to its router; the routers' prefixes
    are static, so they are the leading segments of the requested path.
    """
    route = scope.get("route")
    template = getattr(route, "path", None) if isinstance(route, BaseRoute) else None
    if not isinstance(template, str):
        return UNMATCHED_ROUTE
    segments = scope["path"].rstrip("/").split("/")
    prefix_length = len(segments) - len(template.rstrip("/").split("/"))
    return "/".join(segments[: prefix_length + 1]) + template if prefix_length > 0 else template


class MetricsMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        status_code = 500
        started = time.perf_counter()

        async def send_with_status(message: Message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = message["status"]
            await send(message)

        try:
            await self.app(scope, receive, send_with_status)
        finally:
            route, method = route_template(scope), scope["method"]
            metrics.HTTP_REQUESTS.labels(method=method, route=route, status=status_code).inc()
            metrics.HTTP_LATENCY.labels(method=method, route=route).observe(
                time.perf_counter() - started
            )
