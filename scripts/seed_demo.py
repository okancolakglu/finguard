"""Seed local demo data for the web UI.

Run with ``make seed`` (or ``docker compose --profile seed run --rm seed``). Standard
library only; everything goes through the public API except the admin, which is created
with the ``create-admin`` CLI command (the password travels in an environment variable,
never on a command line). Re-running is safe: existing users, accounts and deposits are
skipped, and transfers reuse fixed Idempotency-Keys, so they are replayed, not repeated.

The demo accounts are for local demos only. Their shared password is documented in the
README and is not a secret.
"""

import json
import os
import subprocess  # nosec B404
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from http import HTTPStatus
from typing import Any, Final

API_URL: Final = os.environ.get("SEED_API_URL", "http://api:8000").rstrip("/") + "/api/v1"
PASSWORD: Final = os.environ.get("SEED_DEMO_PASSWORD") or "demo copper kite 2026"
DOMAIN: Final = "demo.example"
TIMEOUT_SECONDS: Final = 10
MAX_RETRY_AFTER_SECONDS: Final = 60


DEMO_USERS: Final = (
    ("ada", "USER"),
    ("bob", "USER"),
    ("carol", "USER"),
    ("analyst", "ANALYST"),
    ("admin", "ADMIN"),
)


class SeedError(Exception):
    """An API answer that the seed cannot continue from."""


@dataclass(frozen=True)
class Response:
    status: int
    headers: dict[str, str]
    body: Any


def request(
    method: str,
    path: str,
    *,
    token: str | None = None,
    body: object = None,
    headers: dict[str, str] | None = None,
) -> Response:
    """One API call that waits out rate limits, so the seed can be re-run back to back."""
    all_headers = {"Accept": "application/json", **(headers or {})}
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        all_headers["Content-Type"] = "application/json"
    if token is not None:
        all_headers["Authorization"] = f"Bearer {token}"
    while True:
        req = urllib.request.Request(  # noqa: S310 - fixed http URL from configuration
            API_URL + path, data=data, headers=all_headers, method=method
        )
        try:
            # The URL comes from SEED_API_URL and points at the local API (http only).
            with urllib.request.urlopen(req, timeout=TIMEOUT_SECONDS) as raw:  # noqa: S310  # nosec B310
                response = _response(raw.status, dict(raw.headers), raw.read())
        except urllib.error.HTTPError as error:
            response = _response(error.code, dict(error.headers), error.read())
        if response.status != HTTPStatus.TOO_MANY_REQUESTS:
            return response
        wait = min(int(response.headers.get("retry-after", "1")), MAX_RETRY_AFTER_SECONDS)
        print(f"   rate limited, waiting {wait} s")
        time.sleep(wait)


def _response(status: int, headers: dict[str, str], payload: bytes) -> Response:
    lowered = {name.lower(): value for name, value in headers.items()}
    return Response(status, lowered, json.loads(payload) if payload else None)


def expect(response: Response, *statuses: int) -> Any:
    if response.status not in statuses:
        msg = f"expected HTTP {statuses}, got {response.status}: {response.body}"
        raise SeedError(msg)
    return response.body


@dataclass
class Person:
    name: str
    token: str = ""
    user_id: str = ""
    accounts: dict[str, str] = field(default_factory=dict)

    @property
    def email(self) -> str:
        return f"{self.name}@{DOMAIN}"

    def call(self, method: str, path: str, **kwargs: Any) -> Response:
        return request(method, path, token=self.token, **kwargs)


def wait_until_ready() -> None:
    for _ in range(60):
        try:
            if request("GET", "/health/ready").status == HTTPStatus.OK:
                return
        except OSError:
            pass
        time.sleep(1)
    msg = "the API did not become ready within 60 s"
    raise SeedError(msg)


def login(person: Person) -> bool:
    body = {"email": person.email, "password": PASSWORD}
    response = request("POST", "/auth/login", body=body)
    if response.status == HTTPStatus.UNAUTHORIZED:
        return False
    person.token = expect(response, HTTPStatus.OK)["access_token"]
    person.user_id = expect(person.call("GET", "/users/me"), HTTPStatus.OK)["id"]
    return True


def ensure_admin() -> Person:
    admin = Person("admin")
    if login(admin):
        print(f"   {admin.email}: exists")
        return admin
    # subprocess runs only the project's own CLI: fixed argument list, no shell.
    result = subprocess.run(  # noqa: S603  # nosec B603
        [sys.executable, "-m", "app.cli", "create-admin", "--email", admin.email],
        env={**os.environ, "ADMIN_PASSWORD": PASSWORD},
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0 or not login(admin):
        msg = (
            f"{admin.email} could not be created or signed in; if it exists with another "
            "password, reset the demo database (docker compose down -v)"
        )
        raise SeedError(msg)
    print(f"   {admin.email}: created with the CLI")
    return admin


def ensure_user(name: str) -> Person:
    person = Person(name)
    if login(person):
        print(f"   {person.email}: exists")
        return person
    body = {"email": person.email, "password": PASSWORD}
    expect(request("POST", "/auth/register", body=body), HTTPStatus.CREATED)
    if not login(person):
        msg = f"{person.email} was registered but cannot sign in"
        raise SeedError(msg)
    print(f"   {person.email}: registered")
    return person


def ensure_role(admin: Person, person: Person, role: str) -> None:
    body = {"role": role}
    expect(admin.call("PATCH", f"/users/{person.user_id}/role", body=body), HTTPStatus.OK)


def ensure_accounts(person: Person, currencies: tuple[str, ...]) -> None:
    existing = expect(person.call("GET", "/accounts"), HTTPStatus.OK)
    person.accounts = {account["currency"]: account["id"] for account in existing}
    for currency in currencies:
        if currency not in person.accounts:
            body = {"currency": currency}
            created = expect(person.call("POST", "/accounts", body=body), HTTPStatus.CREATED)
            person.accounts[currency] = created["id"]


def ensure_deposit(admin: Person, owner: Person, currency: str, amount: str) -> None:
    """Deposits have no idempotency key, so only an account without entries gets one."""
    account_id = owner.accounts[currency]
    ledger = expect(owner.call("GET", f"/accounts/{account_id}/ledger?limit=1"), HTTPStatus.OK)
    if ledger["items"]:
        return
    body = {"amount": amount, "reference": "Opening balance"}
    path = f"/admin/accounts/{account_id}/deposit"
    expect(admin.call("POST", path, body=body), HTTPStatus.CREATED)
    print(f"   deposit {amount} {currency} to {owner.email}")


def transfer(
    key: str, sender: Person, recipient: Person, amount: str, description: str
) -> dict[str, Any]:
    body = {
        "source_account_id": sender.accounts["EUR"],
        "destination_account_id": recipient.accounts["EUR"],
        "amount": amount,
        "description": description,
    }
    response = sender.call(
        "POST", "/transfers", body=body, headers={"Idempotency-Key": f"seed-demo-{key}"}
    )
    result: dict[str, Any] = expect(response, HTTPStatus.CREATED)
    replayed = response.headers.get("idempotent-replayed") == "true"
    print(f"   {key}: {result['status']}{' (replayed)' if replayed else ''}")
    return result


def reject_if_open(analyst: Person, transfer_id: str) -> None:
    current = expect(analyst.call("GET", f"/transfers/{transfer_id}"), HTTPStatus.OK)
    if current["status"] != "FLAGGED":
        return
    body = {"note": "Customer did not recognise the payment."}
    path = f"/fraud/transactions/{transfer_id}/reject"
    expect(analyst.call("POST", path, body=body), HTTPStatus.OK)
    print("   the analyst rejected the flagged equipment payment")


def seed() -> None:
    print("1. Users")
    admin = ensure_admin()
    analyst = ensure_user("analyst")
    ensure_role(admin, analyst, "ANALYST")
    ada, bob, carol = (ensure_user(name) for name in ("ada", "bob", "carol"))

    print("2. Accounts and deposits")
    ensure_accounts(ada, ("EUR", "USD"))
    ensure_accounts(bob, ("EUR",))
    ensure_accounts(carol, ("EUR",))
    ensure_deposit(admin, ada, "EUR", "20000.00")
    ensure_deposit(admin, ada, "USD", "2400.00")
    ensure_deposit(admin, bob, "EUR", "8000.00")
    ensure_deposit(admin, carol, "EUR", "500.00")

    print("3. Transfers")
    transfer("ada-bob-dinner", ada, bob, "125.50", "Dinner")
    transfer("ada-bob-groceries", ada, bob, "62.90", "Groceries")
    transfer("bob-ada-cinema", bob, ada, "40.00", "Cinema tickets")
    transfer("carol-bob-concert", carol, bob, "75.00", "Concert")
    # Large first payments to a new recipient are held for review (FLAGGED).
    transfer("ada-carol-flat", ada, carol, "6000.00", "Deposit for flat")
    equipment = transfer("bob-carol-equipment", bob, carol, "5500.00", "Equipment")
    reject_if_open(analyst, equipment["id"])


def main() -> int:
    print(f"Seeding demo data through {API_URL}")
    try:
        wait_until_ready()
        seed()
    except (SeedError, OSError, KeyError) as error:
        print(f"\nSeed failed: {error!r}")
        return 1
    print("\nDone. Sign in at http://127.0.0.1:8080 with the demo accounts listed in the README:")
    for name, role in DEMO_USERS:
        print(f"   {name + '@' + DOMAIN:<24}{role}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
