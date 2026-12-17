"""Resolves the real client address behind trusted reverse proxies.

``X-Forwarded-For`` is only honoured when the direct peer is a configured proxy, and
the chain is walked from the right: the first address that is not a trusted proxy is
the client. Anything a client puts further left is ignored, so it cannot spoof its IP.
"""

from collections.abc import Sequence
from ipaddress import IPv4Address, IPv4Network, IPv6Address, IPv6Network, ip_address

from starlette.datastructures import Headers
from starlette.types import ASGIApp, Receive, Scope, Send

Network = IPv4Network | IPv6Network


def _parse(value: str) -> IPv4Address | IPv6Address | None:
    try:
        return ip_address(value.strip())
    except ValueError:
        return None


def resolve_client(peer: str, forwarded_for: str | None, trusted: Sequence[Network]) -> str:
    def is_trusted(address: IPv4Address | IPv6Address | None) -> bool:
        return address is not None and any(address in network for network in trusted)

    if not forwarded_for or not is_trusted(_parse(peer)):
        return peer
    client = peer
    for hop in reversed(forwarded_for.split(",")):
        address = _parse(hop)
        if address is None:
            break  # malformed entry: keep the last address we could verify
        client = str(address)
        if not is_trusted(address):
            break
    return client


class TrustedProxyMiddleware:
    def __init__(self, app: ASGIApp, *, trusted: Sequence[Network]) -> None:
        self.app = app
        self._trusted = tuple(trusted)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        client = scope.get("client")
        if scope["type"] == "http" and client and self._trusted:
            host, port = client
            forwarded_for = Headers(scope=scope).get("x-forwarded-for")
            scope["client"] = (resolve_client(host, forwarded_for, self._trusted), port)
        await self.app(scope, receive, send)
