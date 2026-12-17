"""The caller's IP address, as seen by the API."""

from ipaddress import IPv4Address, IPv6Address, ip_address

from fastapi import Request


def client_ip(request: Request) -> IPv4Address | IPv6Address | None:
    if request.client is None:
        return None
    try:
        return ip_address(request.client.host)
    except ValueError:
        return None
