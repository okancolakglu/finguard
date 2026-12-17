"""Adds the X-RateLimit-* headers chosen by the rate-limit dependencies to the response."""

from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

STATE_KEY = "rate_limit_headers"


class RateLimitHeadersMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                values = scope.get("state", {}).get(STATE_KEY)
                if values:
                    headers = MutableHeaders(scope=message)
                    for name, value in values.items():
                        headers[name] = value
            await send(message)

        await self.app(scope, receive, send_with_headers)
