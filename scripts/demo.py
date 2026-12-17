"""Walk through FinGuard's main flows against a running API.

Run with ``make demo`` (or ``sh scripts/demo.sh``): it creates a throwaway admin with the
CLI and runs this script in a container next to the API. Standard library only.

Flows: a completed transfer, an idempotent replay and a reused key, a FLAGGED transfer
approved by an analyst, a FLAGGED transfer rejected by an analyst, the per-user transfer
rate limit, and the ledger reconciliation.
"""

import json
import os
import secrets
import sys
import time
import urllib.error
import urllib.request
import uuid
from dataclasses import dataclass, field
from http import HTTPStatus
from typing import Any, Final

API_URL: Final = os.environ.get("DEMO_API_URL", "http://api:8000").rstrip("/") + "/api/v1"
TIMEOUT_SECONDS: Final = 10
MAX_RETRY_AFTER_SECONDS: Final = 60
COLOR: Final = sys.stdout.isatty() and "NO_COLOR" not in os.environ


def paint(text: str, code: str) -> str:
    return f"\033[{code}m{text}\033[0m" if COLOR else text


def heading(number: int, title: str) -> None:
    print(f"\n{paint(f'{number}. {title}', '1;36')}")


def note(text: str) -> None:
    print(f"   {text}")


def passed(text: str) -> None:
    print(f"   {paint('OK', '1;32')} {text}")


class DemoError(Exception):
    """An API answer that contradicts the walkthrough."""


@dataclass(frozen=True)
class Response:
    status: int
    headers: dict[str, str]
    body: Any

    def error_code(self) -> str | None:
        if isinstance(self.body, dict) and isinstance(self.body.get("error"), dict):
            return str(self.body["error"]["code"])
        return None


def request(
    method: str,
    path: str,
    *,
    token: str | None = None,
    body: object = None,
    headers: dict[str, str] | None = None,
) -> Response:
    all_headers = {"Accept": "application/json", **(headers or {})}
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        all_headers["Content-Type"] = "application/json"
    if token is not None:
        all_headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(  # noqa: S310 - fixed http URL from configuration
        API_URL + path, data=data, headers=all_headers, method=method
    )
    try:
        # The URL comes from DEMO_API_URL and points at the local API (http only).
        with urllib.request.urlopen(req, timeout=TIMEOUT_SECONDS) as raw:  # noqa: S310  # nosec B310
            return _response(raw.status, dict(raw.headers), raw.read())
    except urllib.error.HTTPError as error:
        return _response(error.code, dict(error.headers), error.read())


def _response(status: int, headers: dict[str, str], payload: bytes) -> Response:
    lowered = {name.lower(): value for name, value in headers.items()}
    return Response(status, lowered, json.loads(payload) if payload else None)


def expect(response: Response, status: int) -> Any:
    if response.status != status:
        msg = f"expected HTTP {status}, got {response.status}: {response.body}"
        raise DemoError(msg)
    return response.body


def patient(method: str, path: str, **kwargs: Any) -> Response:
    """Setup requests wait out rate limits, so the demo can be run several times in a row."""
    while True:
        response = request(method, path, **kwargs)
        if response.status != HTTPStatus.TOO_MANY_REQUESTS:
            return response
        wait = min(int(response.headers.get("retry-after", "1")), MAX_RETRY_AFTER_SECONDS)
        note(paint(f"rate limited during setup, waiting {wait} s", "33"))
        time.sleep(wait)


@dataclass
class Actor:
    name: str
    email: str
    token: str = ""
    user_id: str = ""
    account_id: str = ""
    password: str = field(default_factory=lambda: "demo " + secrets.token_urlsafe(18))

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
    raise DemoError(msg)


def login(actor: Actor) -> None:
    body = {"email": actor.email, "password": actor.password}
    actor.token = expect(patient("POST", "/auth/login", body=body), 200)["access_token"]


def register(name: str, run: str) -> Actor:
    actor = Actor(name, f"{name.lower()}-{run}@demo.example")
    body = {"email": actor.email, "password": actor.password}
    actor.user_id = expect(patient("POST", "/auth/register", body=body), 201)["id"]
    login(actor)
    return actor


def open_account(actor: Actor) -> None:
    response = patient("POST", "/accounts", token=actor.token, body={"currency": "EUR"})
    actor.account_id = expect(response, 201)["id"]


def account(actor: Actor, account_id: str | None = None) -> dict[str, Any]:
    body: dict[str, Any] = expect(
        actor.call("GET", f"/accounts/{account_id or actor.account_id}"), 200
    )
    return body


def balances(actor: Actor) -> str:
    body = account(actor)
    return (
        f"balance {body['balance']}, held {body['held_amount']}, "
        f"available {body['available_balance']}"
    )


def transfer(
    sender: Actor, recipient: Actor, amount: str, key: str | None = None
) -> tuple[Response, str]:
    key = key or f"demo-{uuid.uuid4()}"
    body = {
        "source_account_id": sender.account_id,
        "destination_account_id": recipient.account_id,
        "amount": amount,
        "description": f"Demo payment to {recipient.name}",
    }
    return sender.call("POST", "/transfers", body=body, headers={"Idempotency-Key": key}), key


def set_up(run: str) -> dict[str, Actor]:
    heading(1, "Set-up: users, roles, accounts and a deposit")
    admin = Actor("Admin", os.environ["DEMO_ADMIN_EMAIL"])
    admin.password = os.environ["DEMO_ADMIN_PASSWORD"]
    login(admin)
    cast = {name: register(name, run) for name in ("Alice", "Bob", "Carol", "Dave", "Erin")}
    erin = cast["Erin"]
    role = {"role": "ANALYST"}
    expect(patient("PATCH", f"/users/{erin.user_id}/role", token=admin.token, body=role), 200)
    login(erin)  # the new role is in the next access token
    for name in ("Alice", "Bob", "Carol", "Dave"):
        open_account(cast[name])
    deposit = {"amount": "20000.00", "reference": "Demo opening balance"}
    path = f"/admin/accounts/{cast['Alice'].account_id}/deposit"
    expect(patient("POST", path, token=admin.token, body=deposit), 201)
    note("Alice, Bob, Carol and Dave are customers with one EUR account each;")
    note("Erin was promoted to ANALYST by the admin.")
    passed(f"Alice received a deposit from the treasury: {balances(cast['Alice'])}")
    return {"Admin": admin, **cast}


def completed_transfer_and_replay(alice: Actor, bob: Actor) -> None:
    heading(2, "A normal transfer, then the same request again")
    response, key = transfer(alice, bob, "150.00")
    first = expect(response, 201)
    passed(f"Alice -> Bob 150.00: {first['status']} (transfer {first['id']})")
    replay, _ = transfer(alice, bob, "150.00", key)
    if expect(replay, 201) != first or replay.headers.get("idempotent-replayed") != "true":
        msg = "the replay did not return the stored response"
        raise DemoError(msg)
    passed("Same Idempotency-Key again: the stored 201 is replayed, Idempotent-Replayed: true")
    reused, _ = transfer(alice, bob, "999.00", key)
    expect(reused, 422)
    passed(f"Same key with a different amount: 422 {reused.error_code()}")
    note(f"Alice: {balances(alice)} (charged once)")


def flagged_transfer(alice: Actor, recipient: Actor, amount: str) -> str:
    response, _ = transfer(alice, recipient, amount)
    body = expect(response, 201)
    if body["status"] != "FLAGGED":
        msg = f"expected FLAGGED, got {body['status']}"
        raise DemoError(msg)
    passed(f"Alice -> {recipient.name} {amount} (new recipient, large amount): FLAGGED")
    note(f"Alice: {balances(alice)}")
    return str(body["id"])


def show_alert(analyst: Actor, transfer_id: str) -> None:
    alerts = expect(analyst.call("GET", "/fraud/alerts?review_status=OPEN&limit=200"), 200)
    alert = next(item for item in alerts["items"] if item["transaction_id"] == transfer_id)
    detail = expect(analyst.call("GET", f"/fraud/alerts/{alert['id']}"), 200)
    fired = [
        f"{rule['code']} +{rule['score']}" for rule in detail["rule_results"] if rule["triggered"]
    ]
    note(f"Erin sees the OPEN alert; rules that fired: {', '.join(fired)}")


def review(analyst: Actor, transfer_id: str, decision: str, reason: str) -> str:
    path = f"/fraud/transactions/{transfer_id}/{decision}"
    body = expect(analyst.call("POST", path, body={"note": reason}), 200)
    return str(body["transaction"]["status"])


def hold_and_review(cast: dict[str, Actor]) -> None:
    alice, erin = cast["Alice"], cast["Erin"]
    heading(3, "A FLAGGED transfer, approved by an analyst")
    first = flagged_transfer(alice, cast["Carol"], "6000.00")
    show_alert(erin, first)
    status = review(erin, first, "approve", "Customer confirmed the payment by phone.")
    passed(f"Erin approves: {status}; Carol: {balances(cast['Carol'])}")

    heading(4, "A FLAGGED transfer, rejected by an analyst")
    second = flagged_transfer(alice, cast["Dave"], "5500.00")
    status = review(erin, second, "reject", "Customer did not recognise the payment.")
    passed(f"Erin rejects: {status}; the hold is released, nothing moves")
    note(f"Alice: {balances(alice)}; Dave: {balances(cast['Dave'])}")


def rate_limit(dave: Actor, bob: Actor) -> None:
    heading(5, "Rate limiting: Dave retries a transfer he cannot afford")
    for attempt in range(1, 101):
        response, _ = transfer(dave, bob, "1.00")
        if response.status == HTTPStatus.TOO_MANY_REQUESTS:
            retry_after = response.headers.get("retry-after")
            passed(f"Attempt {attempt}: 429 {response.error_code()}, Retry-After {retry_after} s")
            note(f"Attempts 1-{attempt - 1} were 422 insufficient_funds; they count too.")
            return
        expect(response, 422)
    msg = "no 429 after 100 attempts"
    raise DemoError(msg)


def reconcile(admin: Actor, alice: Actor) -> None:
    heading(6, "Ledger reconciliation")
    ledger = expect(alice.call("GET", f"/accounts/{alice.account_id}/ledger"), 200)
    for entry in reversed(ledger["items"]):
        note(f"#{entry['entry_seq']} {entry['direction']:<6} {entry['amount']:>12}")
    report = expect(admin.call("GET", "/admin/ledger/verify"), 200)
    if not report["healthy"]:
        msg = f"ledger discrepancies: {report['discrepancies']}"
        raise DemoError(msg)
    passed("Every balance equals SUM(credits) - SUM(debits) of its ledger entries")


def main() -> int:
    run = f"{int(time.time())}-{secrets.token_hex(2)}"
    print(paint(f"FinGuard demo against {API_URL}", "1"))
    try:
        wait_until_ready()
        cast = set_up(run)
        completed_transfer_and_replay(cast["Alice"], cast["Bob"])
        hold_and_review(cast)
        rate_limit(cast["Dave"], cast["Bob"])
        reconcile(cast["Admin"], cast["Alice"])
    except (DemoError, OSError, KeyError, StopIteration) as error:
        print(paint(f"\nDemo failed: {error!r}", "1;31"))
        return 1
    print(paint("\nDemo finished: all steps behaved as expected.", "1;32"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
