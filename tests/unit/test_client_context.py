from ipaddress import IPv6Address, ip_address

import pytest
from starlette.requests import Request

from app.api.v1.routers.transfers import client_context


def _request(client: tuple[str, int] | None) -> Request:
    return Request({"type": "http", "headers": [], "client": client})


@pytest.mark.parametrize(
    ("client", "expected"),
    [
        (("203.0.113.7", 5000), ip_address("203.0.113.7")),
        (("::1", 5000), IPv6Address("::1")),
        (("testclient", 5000), None),  # not an IP (e.g. Starlette's TestClient)
        (None, None),  # e.g. a Unix socket
    ],
)
def test_client_ip_is_parsed_or_omitted(client: tuple[str, int] | None, expected: object) -> None:
    context = client_context(_request(client), location="TR", device_id="d-1")

    assert context.ip_address == expected
    assert (context.location_country, context.device_id) == ("TR", "d-1")
