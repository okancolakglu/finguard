"""Security headers, body size limit, trusted proxies and CORS."""

from collections.abc import AsyncIterator
from ipaddress import ip_network

import pytest
from fastapi import FastAPI, Request
from httpx import ASGITransport, AsyncClient
from starlette.routing import Route

from app.api.errors import register_exception_handlers
from app.main import create_app
from app.middleware.body_limit import BodySizeLimitMiddleware
from app.middleware.metrics import route_template
from app.middleware.request_context import RequestContextMiddleware
from app.middleware.security_headers import HSTS, SecurityHeadersMiddleware
from app.middleware.trusted_proxy import TrustedProxyMiddleware, resolve_client
from tests.unit.conftest import make_settings

PROXIES = [ip_network("10.0.0.0/8"), ip_network("fd00::/8")]


def _app() -> FastAPI:
    app = FastAPI()
    register_exception_handlers(app)

    @app.post("/echo")
    async def echo(request: Request) -> dict[str, int]:
        return {"size": len(await request.body())}

    @app.get("/whoami")
    async def whoami(request: Request) -> dict[str, str | None]:
        return {"client": request.client.host if request.client else None}

    @app.get("/docs")
    async def docs() -> dict[str, str]:
        return {}

    return app


async def _client(app: FastAPI, peer: str = "127.0.0.1") -> AsyncClient:
    transport = ASGITransport(app=app, client=(peer, 1234))
    return AsyncClient(transport=transport, base_url="http://test")


# ---------------------------------------------------------------- security headers


@pytest.mark.parametrize("hsts", [True, False])
async def test_api_responses_carry_security_headers(hsts: bool) -> None:
    app = _app()
    app.add_middleware(SecurityHeadersMiddleware, hsts=hsts)
    async with await _client(app) as client:
        response = await client.get("/whoami")

    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"
    assert response.headers["Referrer-Policy"] == "no-referrer"
    assert (
        response.headers["Content-Security-Policy"] == "default-src 'none'; frame-ancestors 'none'"
    )
    assert response.headers["Cache-Control"] == "no-store"
    assert response.headers.get("Strict-Transport-Security") == (HSTS if hsts else None)


async def test_the_docs_page_is_not_blocked_by_the_api_csp() -> None:
    app = _app()
    app.add_middleware(SecurityHeadersMiddleware, hsts=False)
    async with await _client(app) as client:
        response = await client.get("/docs")

    assert "Content-Security-Policy" not in response.headers
    assert response.headers["X-Content-Type-Options"] == "nosniff"


# ---------------------------------------------------------------- body size limit


@pytest.fixture
async def limited() -> AsyncIterator[AsyncClient]:
    app = _app()
    app.add_middleware(BodySizeLimitMiddleware, max_bytes=1024)
    app.add_middleware(RequestContextMiddleware)
    async with await _client(app) as client:
        yield client


async def test_bodies_up_to_the_limit_pass(limited: AsyncClient) -> None:
    response = await limited.post("/echo", content=b"x" * 1024)

    assert (response.status_code, response.json()) == (200, {"size": 1024})


async def test_a_declared_oversized_body_is_rejected_with_the_error_envelope(
    limited: AsyncClient,
) -> None:
    response = await limited.post("/echo", content=b"x" * 1025)

    assert response.status_code == 413
    error = response.json()["error"]
    assert error["code"] == "payload_too_large"
    assert error["request_id"] == response.headers["X-Request-ID"]


async def test_a_streamed_body_without_length_is_counted(limited: AsyncClient) -> None:
    async def chunks() -> AsyncIterator[bytes]:
        for _ in range(5):
            yield b"x" * 300

    response = await limited.post("/echo", content=chunks())

    assert "content-length" not in response.request.headers
    assert response.status_code == 413


# ---------------------------------------------------------------- trusted proxies


@pytest.mark.parametrize(
    ("peer", "forwarded_for", "expected"),
    [
        ("203.0.113.9", "198.51.100.1", "203.0.113.9"),  # untrusted peer: header ignored
        ("10.0.0.2", None, "10.0.0.2"),  # trusted peer without header
        ("10.0.0.2", "198.51.100.1", "198.51.100.1"),
        ("10.0.0.2", "1.1.1.1, 198.51.100.1", "198.51.100.1"),  # spoofed left part ignored
        ("10.0.0.2", "198.51.100.1, 10.0.0.7", "198.51.100.1"),  # two proxy hops
        ("10.0.0.2", "10.0.0.9, 10.0.0.7", "10.0.0.9"),  # only proxies: leftmost
        ("10.0.0.2", "garbage, 10.0.0.7", "10.0.0.7"),  # malformed: last verified hop
        ("fd00::1", "2001:db8::5", "2001:db8::5"),
    ],
)
def test_client_address_resolution(peer: str, forwarded_for: str | None, expected: str) -> None:
    assert resolve_client(peer, forwarded_for, PROXIES) == expected


async def test_the_middleware_rewrites_the_client_address() -> None:
    app = _app()
    app.add_middleware(TrustedProxyMiddleware, trusted=PROXIES)
    async with await _client(app, peer="10.0.0.2") as client:
        behind_proxy = await client.get("/whoami", headers={"X-Forwarded-For": "198.51.100.1"})
    async with await _client(app, peer="203.0.113.9") as client:
        direct = await client.get("/whoami", headers={"X-Forwarded-For": "198.51.100.1"})

    assert behind_proxy.json() == {"client": "198.51.100.1"}
    assert direct.json() == {"client": "203.0.113.9"}


# ---------------------------------------------------------------- CORS


async def test_cors_allows_only_configured_origins() -> None:
    app = create_app(make_settings(cors_allowed_origins="https://app.example"))
    preflight = {
        "Access-Control-Request-Method": "POST",
        "Access-Control-Request-Headers": "authorization,idempotency-key",
    }
    async with await _client(app) as client:
        allowed = await client.options(
            "/api/v1/transfers", headers={"Origin": "https://app.example", **preflight}
        )
        denied = await client.options(
            "/api/v1/transfers", headers={"Origin": "https://evil.example", **preflight}
        )

    assert allowed.status_code == 200
    assert allowed.headers["Access-Control-Allow-Origin"] == "https://app.example"
    assert "access-control-allow-credentials" not in allowed.headers
    assert denied.status_code == 400
    assert "Access-Control-Allow-Origin" not in denied.headers


# ---------------------------------------------------------------- metric route labels


@pytest.mark.parametrize(
    ("path", "template", "expected"),
    [
        ("/api/v1/transfers/123", "/transfers/{transfer_id}", "/api/v1/transfers/{transfer_id}"),
        ("/api/v1/transfers/ABC/", "/transfers/{transfer_id}", "/api/v1/transfers/{transfer_id}"),
        ("/api/v1/transfers", "/transfers", "/api/v1/transfers"),
        ("/metrics", "/metrics", "/metrics"),
        ("/api/v1/x", None, "unmatched"),
    ],
)
def test_route_labels_use_the_template(path: str, template: str | None, expected: str) -> None:
    async def endpoint() -> None:  # pragma: no cover - never called
        return None

    scope = {"path": path, "route": Route(template, endpoint) if template else None}

    assert route_template(scope) == expected
