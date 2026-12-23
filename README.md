# FinGuard

[![CI](https://github.com/okancolakglu/finguard/actions/workflows/ci.yml/badge.svg)](https://github.com/okancolakglu/finguard/actions/workflows/ci.yml)
[![Coverage](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/okancolakglu/finguard/badges/coverage-badge.json)](https://github.com/okancolakglu/finguard/actions/workflows/ci.yml)
![Python 3.12](https://img.shields.io/badge/python-3.12-blue)
![mypy strict](https://img.shields.io/badge/mypy-strict-blue)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

![FinGuard web console: a customer dashboard with EUR and USD balances, 6,000 EUR held while a transfer is under review, and recent activity](docs/images/dashboard-light.png)

![Demo, 19 seconds: Bob signs in and sends 5,200 EUR to a new recipient; the transfer is held for review; an analyst checks the rule breakdown and approves it with a note; the admin's ledger check reports 0 discrepancies](docs/images/demo.gif)

A payment-processing REST API with real-time fraud detection: idempotent transfers on a
double-entry ledger, a rule-based fraud engine with held funds and analyst review, and
the operational pieces a payment service needs (rate limiting, metrics, timeouts,
background jobs), plus a web console for customers, fraud analysts and admins.

**Stack:** Python 3.12 · FastAPI (async) · PostgreSQL 16 (SQLAlchemy 2.0 + asyncpg,
Alembic) · Redis 7 · Docker Compose · pytest · uv · ruff · mypy --strict · k6 ·
web: React 18 + TypeScript · Vite · TanStack Query · Tailwind · Vitest · Playwright

## Features

- **Double-entry ledger.** Every settled money movement writes one DEBIT and one CREDIT
  entry to an append-only ledger (a trigger rejects UPDATE and DELETE). Balances are a
  cache of the ledger; reconciliation proves `SUM(credits) - SUM(debits) == balance` for
  every account. Money is `NUMERIC(19,4)` / `Decimal`, never a float.
- **Idempotent transfers.** An `Idempotency-Key` is required. Redis (`SET NX` lock plus
  a cached response) is the fast path; a `UNIQUE (initiated_by, idempotency_key)`
  constraint is the guarantee, so a retry never moves money twice, even after Redis
  loses its data. Replays return the original response with `Idempotent-Replayed: true`.
- **Concurrency safety.** Both accounts are locked with `SELECT … FOR UPDATE`, always
  in ascending id order, so opposite transfers cannot deadlock. Lock waits and
  statements are bounded and answer `503` with `Retry-After`.
- **Real-time fraud scoring.** Four configurable rules (velocity, multiple locations,
  amount anomaly with running Welford statistics, large payment to a new recipient)
  score each transfer: COMPLETED, FLAGGED (funds held) or REJECTED. Rules fail open
  one at a time, and no network call happens while account rows are locked.
- **Hold and review.** Analysts approve or reject FLAGGED transfers under the four-eyes
  principle; races between reviewers decide exactly once. A worker releases holds that
  nobody reviewed within 24 hours.
- **Authentication and authorization.** Short-lived JWT access tokens and rotating
  refresh tokens (stored as SHA-256 hashes) with reuse detection that revokes the
  whole token family. argon2id passwords with a NIST-style policy. RBAC with USER,
  ANALYST and ADMIN; other users' resources answer 404, not 403.
- **Abuse protection.** Sliding-window rate limits in an atomic Redis Lua script (per
  user, per IP for auth routes, stricter for transfers and login) with `429` and
  `Retry-After`; login lockout per email and IP; body-size limit; security headers;
  trusted-proxy handling of `X-Forwarded-For`.
- **Observability.** JSON logs with request id, user id and transaction id, with secrets
  redacted; Prometheus metrics for HTTP traffic, transfers, fraud decisions, rule hits,
  replays, rate-limit rejections, lock waits and jobs; liveness and readiness probes
  (readiness also checks that the schema is at the latest migration).
- **Background worker.** Hold expiry and periodic reconciliation run in a separate
  process. PostgreSQL advisory locks keep replicas from running the same job twice.
- **Web console.** A React and TypeScript single-page app served by nginx on the same
  origin as the API: transfers with visible idempotency keys and safe retries, the
  fraud queue with every rule's result, and an admin console with deposits, freezes,
  role changes, ledger verification and health. See [Web UI](#web-ui).
- **Tested against real infrastructure.** Integration tests run against PostgreSQL and
  Redis, including concurrency tests with dozens of simultaneous requests, Redis
  outages and a regression test that fails if Redis is called while rows are locked.

## Quick start

Requires Docker, and `make` (or any POSIX `sh`, such as Git Bash; on Windows, PowerShell
also works, see the table below).

```bash
cp .env.example .env                  # local defaults; change the secrets for anything shared
docker compose up --build -d --wait   # Postgres, Redis, migrations, API, worker and web UI
make seed                             # demo accounts and transfers for the web UI
make demo                             # scripted walkthrough of the main flows
```

The same in PowerShell (no `make` needed):

```powershell
Copy-Item .env.example .env
docker compose up --build -d --wait
docker compose --profile seed run --rm seed
powershell -ExecutionPolicy Bypass -File scripts/demo.ps1
```

Then open the web UI at **http://127.0.0.1:8080** and sign in with one of the
[demo accounts](#demo-accounts).

> Upgrading a stack started before the web UI existed: run `docker compose down` once
> (volumes, and so your data, are kept) before `up`. The compose network now has a fixed
> subnet, and containers attached to the old network would not find each other.

`make demo` (equivalent: `sh scripts/demo.sh`, or `scripts/demo.ps1` on Windows without
`sh`) creates a throwaway admin and runs [`scripts/demo.py`](scripts/demo.py) in a
container next to the API. It shows a
completed transfer, an idempotent replay and a reused key, a FLAGGED transfer approved
and another rejected by an analyst, the transfer rate limit, and a healthy ledger
reconciliation:

```text
3. A FLAGGED transfer, approved by an analyst
   OK Alice -> Carol 6000.00 (new recipient, large amount): FLAGGED
   Alice: balance 19850.0000, held 6000.0000, available 13850.0000
   Erin sees the OPEN alert; rules that fired: NEW_RECIPIENT_LARGE_AMOUNT +40
   OK Erin approves: COMPLETED; Carol: balance 6000.0000, held 0.0000, available 6000.0000
```

Then explore:
- Interactive API docs: http://127.0.0.1:8000/docs (disabled when
  `ENVIRONMENT=production`).
- [`docs/finguard.http`](docs/finguard.http): every endpoint as a request collection for
  the VS Code REST Client.
- Create an admin for your own requests (the password is prompted for or read from
  `ADMIN_PASSWORD`, never passed as an argument):
  `docker compose run --rm api python -m app.cli create-admin --email admin@example.com`

### Troubleshooting

- **"Pool overlaps with other one on this space"** (the address pool overlaps another
  network): the compose network uses `172.30.250.0/24` so the web proxy can have a fixed
  address. Pick a free range in `.env`, for example:

  ```bash
  COMPOSE_SUBNET=172.31.77.0/24
  COMPOSE_IP_RANGE=172.31.77.128/25   # dynamic addresses for the other containers
  WEB_PROXY_IP=172.31.77.10           # inside the subnet, outside the dynamic range
  ```

  Then `docker compose down` and `docker compose up -d --wait`. `TRUSTED_PROXIES` follows
  `WEB_PROXY_IP` as a `/32`; leave it empty in `.env`. For the browser tests, export
  the same `WEB_PROXY_IP` (and `E2E_COMPOSE_NETWORK` if the compose project is not
  named `finguard`).
- **"No address associated with hostname"** from `migrate` after an upgrade: the
  containers are still attached to the old network. Run `docker compose down` once
  (volumes are kept) and start again.
- **Port 8000, 8080, 5432 or 6379 already in use**: stop the other service, or change
  `POSTGRES_PORT` and `REDIS_PORT` in `.env`.

Every `make` target is a thin wrapper; without `make`:

| `make` | Plain command |
|--------|---------------|
| `make up` | `docker compose up --build -d --wait` |
| `make seed` | `docker compose --profile seed run --rm seed` |
| `make migrate` | `docker compose run --rm migrate` (also runs on every `up`) |
| `make demo` | `sh scripts/demo.sh` |
| `make demo` (Windows without `sh`) | `powershell -ExecutionPolicy Bypass -File scripts/demo.ps1` |
| `make logs` | `docker compose logs -f api` |
| `make down` | `docker compose down` |
| `make loadtest` | `sh loadtest/run.sh` |
| `make explain` | `docker compose run --rm --no-deps -v "$PWD/scripts:/srv/scripts:ro" api python -m scripts.explain_queries` |

## Web UI

A browser console at **http://127.0.0.1:8080** (published on the loopback interface
only), started by `docker compose up` as the `web` service.

| Role | Screens |
|------|---------|
| USER | Dashboard with balances and held funds, account ledger, transfer list with filters, a three-step transfer with its `Idempotency-Key` and a retry that reuses it |
| ANALYST | Fraud queue (status, rule and date filters), alert detail with every rule's result, including misses and rule errors, approve or reject with a required note, fraud statistics |
| ADMIN | Admin console: ledger integrity check, health, deposits, account freeze and unfreeze, role changes; plus the analyst screens |

Customers never see fraud scores or rule names; a held transfer is "Under review".
Errors show their message, HTTP status, code and `request_id` (with a Copy button);
`429` and `503` count down `Retry-After` and offer a retry with the same key. Both
themes meet WCAG 2.1 AA (checked with axe in the end-to-end tests), everything works
with the keyboard, and motion respects reduced-motion settings. See [Screenshots](#screenshots).

### Demo accounts

`make seed` creates these accounts. **They are local-only demo credentials:** the
password below is documented on purpose and is not a secret. Never seed a shared or
production environment. Re-running the seed skips what already exists.

| Email | Role | What is there |
|-------|------|---------------|
| `ada@demo.example` | USER | EUR and USD accounts, completed transfers, a 6,000 EUR transfer under review |
| `bob@demo.example` | USER | EUR account, completed transfers, a rejected 5,500 EUR transfer |
| `carol@demo.example` | USER | EUR account |
| `analyst@demo.example` | ANALYST | The open alert for Ada's transfer, a rejected alert, statistics |
| `admin@demo.example` | ADMIN | Admin console |

Password for all five: `demo copper kite 2026`. The admin is created with the
`create-admin` CLI, the password passed in an environment variable. The demo build of
the UI also has a dashed **Demo tools** panel: one-click sign-in as these accounts, a
client location to send with transfers (to trigger the multiple-locations rule), and a
switch that answers the next transfer locally with a chosen error to show its screen
(marked as simulated; nothing is sent). Build without it with `WEB_DEMO_TOOLS=false`.

### How it talks to the API

- **Same origin.** nginx serves the built app and proxies `/api/` to the API, so the
  browser never makes a cross-origin request and `CORS_ALLOWED_ORIGINS` stays empty.
  The static files get a strict Content-Security-Policy; the image has no source maps.
- **Real client addresses.** nginx replaces `X-Forwarded-For` with the client's
  address, and `TRUSTED_PROXIES` trusts only nginx's fixed address (`WEB_PROXY_IP`,
  default `172.30.250.10`, as a `/32`), so per-IP rate limits and the login lockout
  still apply per person. A forged header is ignored, also on direct calls to port 8000.
- **Tokens.** The access token stays in memory; the refresh token is kept in
  `sessionStorage` and rotated on every refresh, with one shared refresh for parallel
  requests ([ADR 0026](docs/adr/0026-browser-token-storage.md)).
- **Money and retries.** Amounts stay decimal strings end to end. Every submission gets
  a new `Idempotency-Key`; "Retry" sends the same request with the same key.
- **Types.** `web/src/api/schema.d.ts` is generated from `/openapi.json`
  (`npm run gen:api` in `web/`); CI fails if it no longer matches the API.

To work on the UI with hot reload (Node.js 22 or newer), keep the stack running and:

```bash
cd web
npm ci
npm run dev        # http://127.0.0.1:5173, proxies /api to the API on :8000
```

## Screenshots

All screens show the local demo data from `make seed`; the money is simulated.

| Light | Dark |
|-------|------|
| ![Customer dashboard in the light theme: balances, held funds and recent activity](docs/images/dashboard-light.png) | ![The same customer dashboard in the dark theme](docs/images/dashboard-dark.png) |

**Transfer held for review.** A first payment of 5,200 EUR to a new recipient scores 40:
the funds are reserved, not moved, and the customer sees "Under review" with the
transfer's idempotency key, never the score or the rule.

![Transfer result: "Under review", 5,200 EUR reserved, with the Idempotency-Key and a retry button that reuses it](docs/images/transfer-flagged.png)

**Analyst alert detail.** Every rule's result, including the ones that did not match,
with the engine's decision and a review that requires a note.

![Fraud alert detail: transaction, engine decision FLAGGED with score 40, four rule cards where only "New recipient, large amount" triggered, and the approve or reject panel](docs/images/alert-detail.png)

**Fraud statistics.** Engine decisions, alert review outcomes and the rules that fired;
each chart has a table view.

![Fraud statistics: counts of scored and flagged transfers and open alerts, with bar charts of engine decisions, alert reviews and rules that fired](docs/images/fraud-stats.png)

**Admin console.** Ledger integrity check, system health, deposits, account lookup and
role changes.

![Admin console: ledger integrity "Healthy: 0 discrepancies", system health with PostgreSQL, Redis and migrations healthy, and the deposit, account and role forms](docs/images/admin-integrity.png)

**Phone.** The customer screens on a 390 px wide viewport, with bottom navigation.

<img src="docs/images/mobile-dashboard.png" width="320" alt="Customer dashboard on a phone: greeting, EUR account with held funds, USD account, and bottom navigation">

## Try it by hand

The same flow with plain HTTP calls against the running stack from the quick start:
two customers, two accounts, an admin deposit, a transfer with an `Idempotency-Key`,
its replay, and the ledger check. The outputs below are from real runs against a fresh
stack; ids and timestamps will differ on yours.

### Bash (curl)

Needs bash, `curl` and `sed` (Git Bash on Windows works). Two small helpers keep
access tokens out of the output and login passwords off the command line:

```bash
API=http://127.0.0.1:8000/api/v1
JSON='Content-Type: application/json'
# login EMAIL PASSWORD: prints the access token (the password never appears on a command line)
login() {
  printf '{"email": "%s", "password": "%s"}' "$1" "$2" \
    | curl -s -X POST "$API/auth/login" -H "$JSON" --data @- \
    | sed -E 's/.*"access_token":"([^"]+)".*/\1/'
}
# field NAME: extracts a string field from a JSON response
field() { sed -E "s/.*\"$1\":\"([^\"]+)\".*/\1/"; }
```

1. Register two customers (registration always creates a USER) and log them in:

```bash
curl -s -X POST "$API/auth/register" -H "$JSON" \
  -d '{"email": "ada@example.com", "password": "violet tram signal orchard"}'; echo
curl -s -X POST "$API/auth/register" -H "$JSON" \
  -d '{"email": "bob@example.com", "password": "violet tram signal orchard"}'; echo
ADA=$(login ada@example.com 'violet tram signal orchard')
BOB=$(login bob@example.com 'violet tram signal orchard')
```
```text
{"id":"8266c772-4716-455e-bbcc-42f9c44017de","email":"ada@example.com","role":"USER","is_active":true,"created_at":"2026-12-17T11:26:55.654219Z"}
{"id":"18810e8b-e2fb-4871-ba0c-fdbac5575f55","email":"bob@example.com","role":"USER","is_active":true,"created_at":"2026-12-17T11:26:55.751650Z"}
```

2. Each opens a EUR account:

```bash
ADA_ACCOUNT=$(curl -s -X POST "$API/accounts" -H "$JSON" -H "Authorization: Bearer $ADA" \
  -d '{"currency": "EUR"}' | field id)
BOB_ACCOUNT=$(curl -s -X POST "$API/accounts" -H "$JSON" -H "Authorization: Bearer $BOB" \
  -d '{"currency": "EUR"}' | field id)
curl -s "$API/accounts" -H "Authorization: Bearer $ADA"; echo
```
```text
[{"id":"6aba2f5e-b15d-4300-a6bb-b151674a4bca","owner_id":"8266c772-4716-455e-bbcc-42f9c44017de","currency":"EUR","status":"ACTIVE","balance":"0.0000","held_amount":"0.0000","available_balance":"0.0000","created_at":"2026-12-17T11:26:56.086939Z"}]
```

3. Create an admin out of band (the CLI reads the password from `ADMIN_PASSWORD`; it
   must satisfy the password policy) and deposit 1,000.00 from the treasury:

```bash
read -rsp 'Admin password (12+ characters): ' ADMIN_PASSWORD; echo; export ADMIN_PASSWORD
docker compose run --rm -e ADMIN_PASSWORD api python -m app.cli create-admin --email admin@example.com
ADMIN=$(login admin@example.com "$ADMIN_PASSWORD")
curl -s -X POST "$API/admin/accounts/$ADA_ACCOUNT/deposit" -H "$JSON" \
  -H "Authorization: Bearer $ADMIN" -d '{"amount": "1000.00", "reference": "Opening balance"}'; echo
```
```text
2026-12-17 11:26:58 [info     ] user_registered                role=ADMIN user_id=26dc160f-4d17-4248-8079-86421bea01a1
created admin 26dc160f-4d17-4248-8079-86421bea01a1
{"transaction":{"id":"d087e6b9-3e93-4cd0-a6f4-e50563f4626b","type":"DEPOSIT","status":"COMPLETED","amount":"1000.0000","currency":"EUR","destination_account_id":"6aba2f5e-b15d-4300-a6bb-b151674a4bca","initiated_by":"26dc160f-4d17-4248-8079-86421bea01a1","reference":"Opening balance","created_at":"2026-12-17T11:26:58.999787Z","completed_at":"2026-12-17T11:26:58.998704Z"},"account":{"id":"6aba2f5e-b15d-4300-a6bb-b151674a4bca","owner_id":"8266c772-4716-455e-bbcc-42f9c44017de","currency":"EUR","status":"ACTIVE","balance":"1000.0000","held_amount":"0.0000","available_balance":"1000.0000","created_at":"2026-12-17T11:26:56.086939Z"}}
```

4. Transfer 125.50 from Ada to Bob with an `Idempotency-Key`, then send the identical
   request again. The second answer is the stored response, marked as a replay; no
   money moves twice:

```bash
KEY="dinner-$(date +%s)"
TRANSFER="{\"source_account_id\": \"$ADA_ACCOUNT\", \"destination_account_id\": \"$BOB_ACCOUNT\",
  \"amount\": \"125.50\", \"description\": \"Dinner\"}"
curl -s -X POST "$API/transfers" -H "$JSON" -H "Authorization: Bearer $ADA" \
  -H "Idempotency-Key: $KEY" -d "$TRANSFER"; echo
curl -si -X POST "$API/transfers" -H "$JSON" -H "Authorization: Bearer $ADA" \
  -H "Idempotency-Key: $KEY" -d "$TRANSFER" | grep -iE '^(HTTP/|idempotent-replayed|\{)'
```
```text
{"id":"127dfc86-8509-41f0-a458-3b57f60fd5b2","status":"COMPLETED","amount":"125.5000","currency":"EUR","source_account_id":"6aba2f5e-b15d-4300-a6bb-b151674a4bca","destination_account_id":"c21397d4-9127-4a2a-ab44-c2e0b9a7918c","description":"Dinner","created_at":"2026-12-17T11:26:59.119256Z","completed_at":"2026-12-17T11:26:59.119256Z"}
HTTP/1.1 201 Created
idempotent-replayed: true
{"id":"127dfc86-8509-41f0-a458-3b57f60fd5b2","status":"COMPLETED","amount":"125.5000","currency":"EUR","source_account_id":"6aba2f5e-b15d-4300-a6bb-b151674a4bca","destination_account_id":"c21397d4-9127-4a2a-ab44-c2e0b9a7918c","description":"Dinner","created_at":"2026-12-17T11:26:59.119256Z","completed_at":"2026-12-17T11:26:59.119256Z"}
```

5. Ada's ledger (newest first) and the reconciliation of every account:

```bash
curl -s "$API/accounts/$ADA_ACCOUNT/ledger" -H "Authorization: Bearer $ADA"; echo
curl -s "$API/admin/ledger/verify" -H "Authorization: Bearer $ADMIN"; echo
unset ADMIN_PASSWORD
```
```text
{"items":[{"id":"7bd97d6e-6fcd-43d6-a120-ec6b1d2303d2","transaction_id":"127dfc86-8509-41f0-a458-3b57f60fd5b2","entry_seq":2,"direction":"DEBIT","amount":"125.5000","balance_after":"874.5000","created_at":"2026-12-17T11:26:59.126274Z"},{"id":"51b2bc21-464e-45de-b3f5-2f856cbb8ecb","transaction_id":"d087e6b9-3e93-4cd0-a6f4-e50563f4626b","entry_seq":1,"direction":"CREDIT","amount":"1000.0000","balance_after":"1000.0000","created_at":"2026-12-17T11:26:59.007735Z"}],"next_cursor":null}
{"healthy":true,"discrepancies":[]}
```

### PowerShell

Windows PowerShell 5.1 or later; no extra tools. Run the blocks in one session:

```powershell
$Api = 'http://127.0.0.1:8000/api/v1'
$Password = 'violet tram signal orchard'
function Invoke-Json($Method, $Path, $Body, $Headers = @{}) {
    $json = if ($Body -is [string]) { $Body } else { $Body | ConvertTo-Json }
    Invoke-RestMethod -Method $Method "$Api$Path" -Headers $Headers -ContentType 'application/json' -Body $json
}
function Get-AuthHeader($Email, $Secret) {
    $token = (Invoke-Json Post '/auth/login' @{ email = $Email; password = $Secret }).access_token
    @{ Authorization = "Bearer $token" }
}
```

1. Register and log in two customers, open their accounts:

```powershell
foreach ($email in 'ada@example.com', 'bob@example.com') {
    Invoke-Json Post '/auth/register' @{ email = $email; password = $Password } | ConvertTo-Json -Compress
}
$Ada = Get-AuthHeader 'ada@example.com' $Password
$Bob = Get-AuthHeader 'bob@example.com' $Password
$AdaAccount = Invoke-Json Post '/accounts' @{ currency = 'EUR' } $Ada
$BobAccount = Invoke-Json Post '/accounts' @{ currency = 'EUR' } $Bob
$AdaAccount | ConvertTo-Json -Compress
```
```text
{"id":"82efd64c-9850-4b7a-87c7-a7a3c1b2cca1","email":"ada@example.com","role":"USER","is_active":true,"created_at":"2026-12-17T11:28:09.481013Z"}
{"id":"84f55248-87ec-4c92-a1df-97b7bdbe22ee","email":"bob@example.com","role":"USER","is_active":true,"created_at":"2026-12-17T11:28:09.554881Z"}
{"id":"be7aa54a-e061-4a1f-aeb7-ce15230ed5a0","owner_id":"82efd64c-9850-4b7a-87c7-a7a3c1b2cca1","currency":"EUR","status":"ACTIVE","balance":"0.0000","held_amount":"0.0000","available_balance":"0.0000","created_at":"2026-12-17T11:28:09.667867Z"}
```

2. Create the admin (password read as a secure string, passed only through the
   environment) and deposit:

```powershell
$secret = Read-Host 'Admin password (12+ characters)' -AsSecureString
$env:ADMIN_PASSWORD = [System.Net.NetworkCredential]::new('', $secret).Password
docker compose run --rm -e ADMIN_PASSWORD api python -m app.cli create-admin --email admin@example.com
$Admin = Get-AuthHeader 'admin@example.com' $env:ADMIN_PASSWORD
$Deposit = Invoke-Json Post "/admin/accounts/$($AdaAccount.id)/deposit" @{ amount = '1000.00'; reference = 'Opening balance' } $Admin
$Deposit.account | ConvertTo-Json -Compress
```
```text
2026-12-17 11:28:11 [info     ] user_registered                role=ADMIN user_id=fc7cd171-463b-4835-a3ca-9b737928ae78
created admin fc7cd171-463b-4835-a3ca-9b737928ae78
{"id":"be7aa54a-e061-4a1f-aeb7-ce15230ed5a0","owner_id":"82efd64c-9850-4b7a-87c7-a7a3c1b2cca1","currency":"EUR","status":"ACTIVE","balance":"1000.0000","held_amount":"0.0000","available_balance":"1000.0000","created_at":"2026-12-17T11:28:09.667867Z"}
```

3. Transfer with an `Idempotency-Key`, then replay it:

```powershell
$Transfer = @{
    source_account_id      = $AdaAccount.id
    destination_account_id = $BobAccount.id
    amount                 = '125.50'
    description            = 'Dinner'
} | ConvertTo-Json
$Headers = $Ada + @{ 'Idempotency-Key' = "dinner-$([guid]::NewGuid())" }
Invoke-Json Post '/transfers' $Transfer $Headers | ConvertTo-Json -Compress
$Replay = Invoke-WebRequest -UseBasicParsing -Method Post "$Api/transfers" -Headers $Headers `
    -ContentType 'application/json' -Body $Transfer
"$($Replay.StatusCode) Idempotent-Replayed: $($Replay.Headers['Idempotent-Replayed'])"
```
```text
{"id":"fd7622ed-f805-4b9b-91ba-433154af7ef0","status":"COMPLETED","amount":"125.5000","currency":"EUR","source_account_id":"be7aa54a-e061-4a1f-aeb7-ce15230ed5a0","destination_account_id":"a5abcaeb-e3ff-4c6d-adb3-c173a2b4a2cb","description":"Dinner","created_at":"2026-12-17T11:28:12.224934Z","completed_at":"2026-12-17T11:28:12.224934Z"}
201 Idempotent-Replayed: true
```

4. Ledger and reconciliation:

```powershell
(Invoke-RestMethod "$Api/accounts/$($AdaAccount.id)/ledger" -Headers $Ada).items |
    ForEach-Object { $_ | ConvertTo-Json -Compress }
Invoke-RestMethod "$Api/admin/ledger/verify" -Headers $Admin | ConvertTo-Json -Compress
Remove-Item Env:ADMIN_PASSWORD
```
```text
{"id":"9642fadf-680e-468f-a749-a12b8c5685d8","transaction_id":"fd7622ed-f805-4b9b-91ba-433154af7ef0","entry_seq":2,"direction":"DEBIT","amount":"125.5000","balance_after":"874.5000","created_at":"2026-12-17T11:28:12.232972Z"}
{"id":"93443837-424a-4af3-82c2-b655d27ef300","transaction_id":"f8ddd66c-22ac-4598-85e3-98bcd5cbf4bc","entry_seq":1,"direction":"CREDIT","amount":"1000.0000","balance_after":"1000.0000","created_at":"2026-12-17T11:28:12.205404Z"}
{"healthy":true,"discrepancies":[]}
```

## Architecture

```mermaid
flowchart LR
    B[Browser] --> N[web: nginx<br/>static app, /api proxy]
    N --> MW
    C[API client] --> MW
    subgraph API[API process]
        MW[Middleware<br/>request id, metrics, trusted proxy,<br/>security headers, body limit, CORS] --> D[Dependencies<br/>auth, RBAC, rate limit]
        D --> R[Routers]
        R --> S[Services<br/>own the transaction]
        S --> F[Fraud engine]
        S --> RP[Repositories]
    end
    RP --> PG[(PostgreSQL)]
    S -->|idempotency, signals| RD[(Redis)]
    D -->|sliding window| RD
    W[Worker<br/>hold expiry, reconciliation] --> PG
    P[Prometheus] -.->|/metrics + token| MW
```

Dependency direction: router → service → repository → model. Routers hold no SQL and
never commit; repositories know nothing about HTTP; services own the unit of work.
A transfer passes the checks in a fixed order: middleware, authentication, rate limit,
idempotency, then row locks, so a rejected request never holds a lock or an
idempotency key.

```
app/
  main.py            app factory + lifespan (engine and Redis created and closed here)
  core/              settings, logging, domain exceptions, metrics, password policy, startup checks
  api/               dependencies, error mapping, rate limiting, OpenAPI metadata, v1 routers
  middleware/        request context, metrics, trusted proxy, security headers, body limit
  services/          business logic; fraud engine and rules in services/fraud/
  repositories/      data access
  models/ schemas/   ORM models / API contract
  db/ infra/         engine and session, Redis stores and Lua scripts
  worker/            background jobs, advisory locks, job runner
alembic/             migrations
scripts/             demo, demo-data seed and query-plan scripts
loadtest/            k6 scenarios
web/                 React + TypeScript console (src/api, src/design, src/features, e2e/)
tests/unit           no infrastructure
tests/integration    real PostgreSQL + Redis
docs/                ADRs, performance report, request collection
```

## API

All endpoints are under `/api/v1`. Authenticate with `Authorization: Bearer <access_token>`.

| Method & path                  | Access              | Purpose                                       |
|--------------------------------|---------------------|-----------------------------------------------|
| `POST /auth/register`          | public              | Create a USER (password policy below)         |
| `POST /auth/login`             | public              | Access token (15 min) + refresh token (7 d)   |
| `POST /auth/refresh`           | refresh token       | Rotate; reusing an old token revokes the login |
| `POST /auth/logout`            | refresh token       | Revoke all tokens of this login               |
| `GET /users/me`                | any user            | Current user                                  |
| `PATCH /users/{id}/role`       | ADMIN               | Change a user's role                          |
| `POST /accounts`               | any user            | Open an account (one per currency)            |
| `GET /accounts`                | any user            | List own accounts                             |
| `GET /accounts/{id}`           | owner, ANALYST, ADMIN | Account details (404 for others)            |
| `GET /accounts/{id}/ledger`    | owner, ANALYST, ADMIN | Ledger entries, newest first; `?cursor=&limit=` (1–200) |
| `PATCH /admin/accounts/{id}/status` | ADMIN          | Freeze / unfreeze (audited)                   |
| `POST /admin/accounts/{id}/deposit` | ADMIN          | Deposit from the currency treasury (audited)  |
| `GET /admin/ledger/verify`     | ADMIN               | Integrity check; `?account_id=` for one account |
| `POST /transfers`              | any user (source owner) | Idempotent transfer; `Idempotency-Key` header required |
| `GET /transfers`               | any user            | My transfers, newest first; `?status=&cursor=&limit=` |
| `GET /transfers/{id}`          | initiator, ANALYST, ADMIN | Current state of a transfer (404 for others) |
| `GET /fraud/alerts`            | ANALYST, ADMIN      | Alert queue, newest first; `?review_status=&rule_code=&from=&to=&cursor=&limit=` |
| `GET /fraud/alerts/{id}`       | ANALYST, ADMIN      | Alert with its transfer, every rule result and sibling alerts |
| `POST /fraud/transactions/{id}/approve` | ANALYST, ADMIN (not the initiator) | Settle a FLAGGED transfer; body `{"note": "…"}` |
| `POST /fraud/transactions/{id}/reject`  | ANALYST, ADMIN (not the initiator) | Release the hold of a FLAGGED transfer; body `{"note": "…"}` |
| `GET /fraud/stats`             | ANALYST, ADMIN      | Counts by decision, rule and review status; `?from=&to=` (default: last 7 days) |

Outside `/api/v1`: `GET /metrics` (Prometheus; bearer `METRICS_TOKEN`, 404 when unset)
and the probes `GET /api/v1/health/live` and `GET /api/v1/health/ready` (Postgres, Redis
and schema version; 503 when not ready).

Conventions:
- **Errors** always use one envelope; `code` is stable, `request_id` matches the
  `X-Request-ID` header and the server logs:
  `{"error": {"code": "insufficient_funds", "message": "…", "request_id": "…"}}`
- **Money** is a string with four decimals in responses (`"125.5000"`) and must be a
  string in requests. Floats, values <= 0, more than four decimals, and amounts above
  `MAX_TRANSFER_AMOUNT` / `MAX_DEPOSIT_AMOUNT` are rejected with 422.
- **Retries:** `429` (rate limit, login lockout), `503` (database busy) and
  `409 idempotency_key_in_use` carry `Retry-After`. Rate-limited responses carry
  `X-RateLimit-Limit`, `X-RateLimit-Remaining` and `X-RateLimit-Reset`.
- **Passwords:** 12–128 characters; not on the common-password list, not a sequence,
  at least 4 distinct characters, not containing the email's local part.
- System (treasury) accounts return 404 on every user-facing endpoint.

## Data model

```mermaid
erDiagram
    users ||--o{ refresh_tokens : "has sessions"
    users ||--o{ accounts : owns
    users ||--o{ transactions : initiates
    users ||--o{ audit_logs : "acts in"
    accounts ||--o| account_stats : "fraud baseline"
    accounts ||--o{ ledger_entries : "is posted to"
    transactions ||--|{ ledger_entries : "settles as"
    transactions ||--o{ fraud_alerts : "raises"
    users ||--o{ fraud_alerts : "reviews"
    accounts ||--o{ transactions : "source / destination"

    users {
        uuid id PK
        string email UK
        string password_hash "argon2id"
        enum role "USER | ANALYST | ADMIN"
        bool is_active
    }
    refresh_tokens {
        uuid id PK
        uuid user_id FK
        uuid family_id "rotation family"
        char token_hash UK "SHA-256"
        timestamptz expires_at
        timestamptz revoked_at
        uuid replaced_by_id FK
    }
    accounts {
        uuid id PK
        uuid owner_id FK "NULL for treasury"
        char currency "ISO 4217"
        bool is_system "treasury"
        numeric balance "cache of the ledger"
        numeric held_amount
        enum status "ACTIVE | FROZEN | CLOSED"
    }
    account_stats {
        uuid account_id PK
        bigint tx_count
        numeric mean_amount "Welford"
        numeric m2 "Welford"
    }
    transactions {
        uuid id PK
        enum type
        enum status
        numeric amount
        char currency
        uuid source_account_id FK
        uuid destination_account_id FK
        uuid initiated_by FK
        string reference
        string idempotency_key "UK with initiated_by"
        char request_hash "SHA-256 of payload"
        json response_body "replayed verbatim"
        smallint fraud_score
        enum fraud_decision "engine verdict, immutable"
        jsonb fraud_evaluation "every rule result"
        inet ip_address
    }
    fraud_alerts {
        uuid id PK
        uuid transaction_id FK
        string rule_code
        smallint score
        jsonb details
        enum review_status "OPEN | CONFIRMED | DISMISSED | EXPIRED"
        uuid reviewed_by FK
        timestamptz reviewed_at
        string review_note
    }
    ledger_entries {
        uuid id PK
        uuid transaction_id FK
        uuid account_id FK
        bigint entry_seq "gap-free per account"
        enum direction "DEBIT | CREDIT"
        numeric amount
        numeric balance_after
    }
    audit_logs {
        uuid id PK
        uuid actor_id FK
        string action
        string entity
        uuid entity_id
        jsonb meta
    }
```

Invariants:
- `ledger_entries` and `audit_logs` are append-only. A database trigger rejects
  `UPDATE` and `DELETE`.
- Every transaction's entries sum to zero.
- Per account, `SUM(credits) - SUM(debits) == balance`, and the `balance_after` chain is
  continuous.
- The sum of all balances, treasury included, is zero. Treasury accounts (one per
  currency) are the counterparty for money entering the system, so their balance goes
  negative.
- `held_amount` equals the sum of the account's FLAGGED transfers awaiting review.
- Hot queries are served by indexes: keyset pages on `(…, created_at, id)` composites,
  and a partial index on FLAGGED transfers for the hold-expiry job.
- `GET /admin/ledger/verify` checks all of these.

See ADRs [0010](docs/adr/0010-ledger-as-source-of-truth.md),
[0011](docs/adr/0011-treasury-system-accounts.md) and
[0012](docs/adr/0012-append-only-enforcement.md).

## Transfer flow

```mermaid
sequenceDiagram
    autonumber
    participant C as Client
    participant API as POST /transfers
    participant R as Redis
    participant DB as PostgreSQL
    participant F as FraudEngine

    C->>API: Bearer token, Idempotency-Key, body
    API->>R: sliding-window Lua script (API + TRANSFER quotas)
    Note over API,C: over the limit → 429 + Retry-After (key untouched)
    API->>R: SET idem:{user}:{key} IN_PROGRESS NX GET EX 60
    alt key exists
        R-->>API: COMPLETED (same hash)
        API-->>C: stored response + Idempotent-Replayed: true
        Note over API,C: IN_PROGRESS → 409 + Retry-After, other hash → 422
    else lock acquired (or Redis down: warn and continue)
        API->>DB: BEGIN, look up (initiated_by, key)
        API->>R: record + read location window (first execution only)
        API->>DB: SELECT both accounts ORDER BY id FOR UPDATE (lock_timeout 3 s)
        API->>DB: look up the key again (a duplicate may have committed meanwhile)
        API->>API: ownership (404), ACTIVE, currency, available balance
        API->>F: evaluate(context): rules use pre-collected signals + indexed reads
        alt score < 40: COMPLETED
            API->>DB: INSERT transaction + stored response, DEBIT/CREDIT entries, balances, stats
        else 40 ≤ score < 80: FLAGGED
            API->>DB: INSERT transaction + alerts, held_amount += amount
        else score ≥ 80: REJECTED
            API->>DB: INSERT transaction + alerts (nothing moves)
        end
        API->>DB: COMMIT (UNIQUE violation → rollback, replay the winner)
        API->>R: SET COMPLETED response EX 86400 (best effort)
        API-->>C: 201 + body
    end
```

Locks are taken in ascending account id order by every money movement (transfers,
reviews, hold expiry), so opposite transfers (A→B and B→A) cannot deadlock. No row
lock is held across a Redis call. A lock wait over `DB_LOCK_TIMEOUT_MS` or a statement
over `DB_STATEMENT_TIMEOUT_MS` rolls back, frees the idempotency key and answers `503`
with `Retry-After`; the client retries with the same key. Validation failures store
nothing and free the key, so a corrected retry can succeed. See ADRs
[0013](docs/adr/0013-idempotency-design.md), [0014](docs/adr/0014-pessimistic-ordered-locking.md)
and [0023](docs/adr/0023-database-timeouts-and-readiness.md).

## Fraud engine

Every transfer is scored by a rule engine before anything moves. Each rule returns a
`RuleResult` (code, triggered, score, details). The engine adds up the weights of the
triggered rules, caps the total at 100 and maps it to an outcome:

| Score | Outcome | Money |
|-------|---------|-------|
| `< FRAUD_FLAG_THRESHOLD` (40) | COMPLETED | Moves now |
| `40 – 79` | FLAGGED | Held (`held_amount`) until an analyst approves or rejects |
| `≥ FRAUD_REJECT_THRESHOLD` (80) | REJECTED | Nothing moves |

| Rule | Fires when (defaults) | Weight | Data |
|------|-----------------------|--------|------|
| `VELOCITY` | ≥ 5 transfers from the source account in the last 5 min (this one is the 6th) | 45 | Indexed DB count, under the lock |
| `MULTI_LOCATION` | > 3 distinct countries **or** IP networks (/24, IPv6 /48) per user in 5 min | 50 | Redis sorted set, collected **before** the lock |
| `AMOUNT_ANOMALY` | amount > 5 × mean (≥ 5 past transfers), or z-score > 3 (≥ 10 past transfers) | 45 | `account_stats` (Welford), under the lock |
| `NEW_RECIPIENT_LARGE_AMOUNT` | amount > 5000 and the user has never completed a transfer to this destination | 40 | Indexed DB lookup, under the lock |

The weights are chosen so that **one rule flags and any two rules reject**: the smallest
single weight is 40 (the flag threshold), the largest is 50 (< 80), and the two smallest
add up to 85 (≥ 80). A unit test checks every subset of the four rules against this table.
Every threshold, window and weight is a setting (`FRAUD_VELOCITY_*`, `FRAUD_LOCATION_*`,
`FRAUD_AMOUNT_*`, `FRAUD_NEW_RECIPIENT_*`), and each rule can be disabled.

```mermaid
flowchart TD
    A[POST /transfers, first execution] --> B[Collect location signal in Redis<br/>1 s timeout, no lock held]
    B -->|Redis down| B2[signal unavailable: MULTI_LOCATION skipped]
    B --> C[Lock both accounts, ordered by id]
    B2 --> C
    C --> D[Validate: ownership, status, currency, available balance]
    D --> E[Run each rule; an exception or failed query<br/>becomes rule_error, never a 500]
    E --> F{score = min of 100 and sum of triggered weights}
    F -->|< 40| G[COMPLETED: post DEBIT/CREDIT, update Welford stats]
    F -->|40–79| H[FLAGGED: hold funds, one alert per triggered rule]
    F -->|≥ 80| I[REJECTED: nothing moves, alerts kept for analysis]
    H --> J{Analyst review, four-eyes}
    J -->|approve| K[Release hold, post entries, update stats, alerts DISMISSED]
    J -->|reject| L[Release hold, alerts CONFIRMED]
    J -->|no review in 24 h| M[Worker releases the hold, alerts EXPIRED]
```

Guarantees:
- **No network call under a row lock.** Redis signals are collected before the accounts
  are locked, only on a request's first execution (never on a replay or a 409). Under
  the lock, rules only compute and run cheap indexed reads in the same transaction. A
  regression test records Redis calls and lock windows and fails if they overlap.
- **Fail-open per rule.** A rule that raises, or whose query fails, contributes 0 and is
  recorded with `rule_error`. Each rule's query runs in a SAVEPOINT, so a database
  error can't abort the money transaction. If Redis is down, `MULTI_LOCATION` is skipped
  and the other rules still decide.
- **Explainable.** `transactions.fraud_evaluation` stores every rule result. The
  verdict (`fraud_decision`) never changes after creation; `status` moves on after review.
- **Private.** The initiator only ever sees the final `status`. Scores, rules and
  alerts are only visible on the ANALYST/ADMIN endpoints.
- **Reviews are safe under concurrency.** A review locks the accounts (id order), then
  the transaction row, and re-checks the status. Two analysts racing get exactly one
  decision. Repeating the same decision returns the current state
  (`already_reviewed: true`). The opposite decision returns 409. The initiator can never
  review their own transfer (`four_eyes_violation`). If an account was frozen while the
  transfer was held, approve returns 409 `settlement_blocked` and changes nothing;
  reject always works.

Clients may send `X-Client-Location` (ISO 3166-1 alpha-2) and `X-Device-Id`. The client
IP comes from the connection.

### How to add a rule

1. Create `app/services/fraud/rules/<name>.py` with a subclass of `FraudRule`. Set a
   unique `code` and implement `async evaluate(ctx) -> RuleResult`, using
   `self.hit(**details)` / `self.miss(**details)`. Use only `ctx`: the pre-collected
   signals, `ctx.stats`, `ctx.now` and the read port `ctx.data`. Never call the network.
2. If it needs a new DB read, add it to `FraudReadPort` and `FraudReadRepository`
   (through `_isolated`, so it runs in a SAVEPOINT). It must be served by an index.
3. If it needs an external signal, collect it before the lock, as
   `LocationSignalCollector` does, and pass it in `FraudContext`.
4. Add `FRAUD_<NAME>_ENABLED`, its parameters and its weight to `Settings` and
   `.env.example`, then register it in `app/services/fraud/registry.py`.
5. Add unit tests for the boundaries, update the weight table test, and add an
   integration scenario.

An ML model fits the same contract: a rule whose `evaluate` scores the context with a
loaded model and returns its contribution and the feature attributions as `details`.
See ADR [0015](docs/adr/0015-fraud-rule-engine.md).

## Security

[SECURITY.md](SECURITY.md) holds the threat model (assets, trust boundaries, threats and
their mitigations) and how to report a vulnerability. In short:

- Access tokens live 15 minutes; refresh tokens rotate on every use, are stored as
  SHA-256 hashes, and a reused token revokes its whole family.
- Passwords are hashed with argon2id. Unknown email and wrong password give the same
  answer; repeated failures lock out the email and IP pair (`429`).
- Resources of other users answer 404, so ids cannot be probed. Staff actions on money
  (deposits, freezes, reviews) are written to an append-only audit log.
- In production the app refuses to start with a placeholder secret, debug mode or
  DEBUG logging, and `/docs` is disabled.
- Logs never contain passwords, tokens or authorization headers; a test runs every flow
  and scans the captured logs for them.
- CI runs `pip-audit` on every locked dependency and `bandit` on the code.

## Operations

| Signal | Where |
|--------|-------|
| Logs | JSON on stdout; every line of a request carries `request_id`, and `user_id` / `transaction_id` once known |
| Metrics | `GET /metrics` (API) and port `WORKER_METRICS_PORT` (worker, internal network only); namespace `finguard_` |
| Probes | `/api/v1/health/live`, `/api/v1/health/ready` (Postgres, Redis, migration head) |

Main metrics: `http_requests_total` and `http_request_duration_seconds` (by route
template), `transfers_total` (by outcome), `fraud_decisions_total`,
`fraud_rule_hits_total`, `fraud_rule_errors_total`, `fraud_reviews_total`,
`idempotent_replays_total`, `rate_limit_rejections_total`, `login_lockouts_total`,
`redis_fail_open_total`, `account_lock_wait_seconds`, `job_runs_total`,
`holds_expired_total` and `ledger_discrepancies` (gauge; anything above 0 should page
someone).

The worker (`python -m app.worker`, the `worker` service in Compose) runs two jobs:
- **Hold expiry** (every 60 s): FLAGGED transfers older than `HOLD_EXPIRY_HOURS` are
  released with reason `HOLD_EXPIRED` and their alerts closed as `EXPIRED`, using the
  same ordered locks and status re-check as an analyst review, so a review and the
  expiry can never both settle a transfer.
- **Reconciliation** (every 300 s): verifies the whole ledger and publishes the number
  of discrepancies. It never changes data.

Each job takes a PostgreSQL advisory lock first, so several worker replicas never run
the same job at the same time. See ADR [0024](docs/adr/0024-background-worker.md).

## Testing

```bash
make test-unit          # fast, no Docker needed
make test-integration   # starts throwaway Postgres/Redis (ports 5433/6380), runs integration tests
make test               # everything, with coverage (fails under 85 %)
make check              # what CI runs: lint, mypy --strict, pip-audit, bandit, alembic check, tests
```

- **Unit tests** cover pure logic: money parsing, the fraud rules and the weight table,
  Welford statistics, the rate limiter's quotas, password policy, startup checks,
  error mapping, the OpenAPI document.
- **Integration tests** run the real application against PostgreSQL 16 and Redis 7:
  auth flows, ledger invariants, transfers, idempotency, fraud scenarios, reviews,
  rate limits, timeouts, metrics, migrations and the worker. Each test starts from
  empty tables and a flushed Redis.
- **Concurrency tests** fire real simultaneous requests: the same key 30 times at once
  (money moves once), 50 transfers racing for one balance (no overdraft), opposite
  transfers (no deadlock), two analysts reviewing the same transfer (one decision),
  spending held funds during a review, hold expiry racing approvals, and concurrent
  worker runs.
- **Failure tests** flush or stop Redis mid-flow (the database still guarantees one
  execution), break single fraud rules (fail open), and force lock and statement
  timeouts (`503`, key reusable).
- **Guard tests** fail if Redis is called while account rows are locked, if a list
  endpoint runs more SQL statements for more items (N+1), or if logs contain a secret.

**Web UI** (in `web/`, Node.js 22 or newer):

```bash
make web-check   # npm run lint, typecheck, test (Vitest) and build
# browser tests against the compose stack, with per-IP sign-in limits raised:
docker compose -f docker-compose.yml -f docker-compose.e2e.yml up --build -d --wait
docker compose -f docker-compose.yml -f docker-compose.e2e.yml --profile seed run --rm seed
cd web && npx playwright install chromium && npx playwright test
```

Pass both files to every compose command while testing: a plain `make seed` would
recreate the API with the normal limits.

- **Vitest** covers the money helpers, the refresh logic (one shared refresh, one retry
  per `401`, forced sign-out on a reused token), idempotency-key reuse, error mapping
  and role routing.
- **Playwright** drives the real stack: register, sign in, open an account, admin
  deposit, a completed transfer and its replay, a FLAGGED transfer approved by an
  analyst and visible in the ledger; the four-eyes lock; the rate-limit countdown; a
  phone viewport; axe accessibility checks in both themes; and two clients with
  different addresses behind the proxy being locked out independently.

`make test-integration` uses `docker-compose.test.yml` and `.env.test`, which raise the
rate limits and the database timeouts on purpose: the concurrency tests queue hundreds
of requests at once.

## Performance

Measured with k6 on one laptop (Docker Desktop, a single uvicorn process, k6 on the
same machine), 30 s per scenario, 0 % errors. The load-test overlay raises the rate
limits and the velocity rule's threshold so the run measures the API, not the limiter;
both still run on every request.

| Scenario | Clients | req/s | p50 | p95 | p99 |
|----------|---------|-------|-----|-----|-----|
| Login (argon2id) | 10 | 29.8 | 340 ms | 417 ms | 443 ms |
| Transfer, full path | 20 | 88.6 | 221 ms | 273 ms | 351 ms |
| Idempotent replay | 20 | 238.5 | 78 ms | 125 ms | 149 ms |
| 50 payers → one merchant account | 50 | 83.4 | 583 ms | 771 ms | 804 ms |

The hot-account scenario shows the cost of row locks: transfers into one account
commit one after another. [docs/performance.md](docs/performance.md) has the setup,
the caveats and `EXPLAIN (ANALYZE, BUFFERS)` plans for the hot queries; every one uses
an index (`make explain` reproduces them).

## Development

```bash
make install           # uv sync
make lint              # ruff check + format check
make format            # auto-format and fix
make typecheck         # mypy --strict
make audit             # pip-audit + bandit
make revision m="..."  # autogenerate an Alembic migration
```

Notes for Windows with Smart App Control enabled. Smart App Control blocks unsigned native
binaries, which affects several tools:
- Use the python.org Python 3.12 (`uv` setting `python-preference = "only-system"`),
  because uv-managed Python builds are unsigned.
- `pyproject.toml` sets `[tool.uv] no-binary-package = ["mypy"]`. `uv sync` then builds the
  locked mypy as pure Python instead of the mypyc-compiled wheel. Results are identical;
  a full check takes about 30 s instead of about 10 s.
- The Makefile runs tools as `uv run python -m <tool>`, not through uv's `.exe`
  launchers.
- Keep the virtualenv outside OneDrive, for example
  `UV_PROJECT_ENVIRONMENT=C:/Users/<you>/.venvs/finguard`, because sync locks files.
- Use `127.0.0.1`, not `localhost`: Windows tries `::1` first and adds about 2 s to
  every connection.

See [CONTRIBUTING.md](CONTRIBUTING.md) for commit conventions and the review checklist.

## Design decisions

Each significant decision has a short Architecture Decision Record in
[docs/adr](docs/adr/README.md):

| # | Decision |
|---|----------|
| [0001](docs/adr/0001-layered-architecture.md) | Layered architecture |
| [0002](docs/adr/0002-money-representation.md) | Money representation |
| [0003](docs/adr/0003-double-entry-ledger-and-holds.md) | Double-entry ledger and fund holds |
| [0004](docs/adr/0004-two-layer-idempotency.md) | Two-layer idempotency |
| [0005](docs/adr/0005-error-model.md) | Error model |
| [0006](docs/adr/0006-real-infrastructure-in-tests.md) | Real infrastructure in integration tests |
| [0007](docs/adr/0007-authentication-tokens.md) | Authentication tokens |
| [0008](docs/adr/0008-authorization-rbac.md) | Authorization (RBAC) |
| [0009](docs/adr/0009-unit-of-work.md) | Unit of work and transaction boundaries |
| [0010](docs/adr/0010-ledger-as-source-of-truth.md) | Ledger as the source of truth |
| [0011](docs/adr/0011-treasury-system-accounts.md) | Treasury (system) accounts |
| [0012](docs/adr/0012-append-only-enforcement.md) | Append-only enforcement in the database |
| [0013](docs/adr/0013-idempotency-design.md) | Idempotency: Redis fast path, database guarantee |
| [0014](docs/adr/0014-pessimistic-ordered-locking.md) | Pessimistic locking with ordered locks |
| [0015](docs/adr/0015-fraud-rule-engine.md) | Fraud scoring as a rule engine |
| [0016](docs/adr/0016-fraud-fail-open-per-rule.md) | Fraud rules fail open, one rule at a time |
| [0017](docs/adr/0017-fraud-signals-before-locks.md) | Collect fraud signals before taking row locks |
| [0018](docs/adr/0018-hold-and-review.md) | Hold and review for suspicious transfers |
| [0019](docs/adr/0019-four-eyes-review.md) | Four-eyes principle for fraud reviews |
| [0020](docs/adr/0020-rate-limiting.md) | Sliding-window rate limiting before idempotency |
| [0021](docs/adr/0021-http-hardening-and-login-lockout.md) | HTTP hardening, trusted proxies and login lockout |
| [0022](docs/adr/0022-metrics-endpoint-protection.md) | Prometheus metrics behind a static bearer token |
| [0023](docs/adr/0023-database-timeouts-and-readiness.md) | Database timeouts answer 503; readiness checks the schema |
| [0024](docs/adr/0024-background-worker.md) | Background jobs in a separate worker with advisory locks |
| [0025](docs/adr/0025-web-console-architecture.md) | Web console: a same-origin SPA behind the trusted proxy |
| [0026](docs/adr/0026-browser-token-storage.md) | Browser token storage: access token in memory, refresh token in sessionStorage |

## Limitations and future work

- **No FX.** One currency per account; a cross-currency transfer is a 422. Multi-currency
  needs FX rates, a conversion leg in the ledger and rounding rules.
- **Rule-based scoring only.** The rules are explainable but hand-tuned. An ML model
  (trained on analyst decisions, which are already stored per alert) fits the same
  rule contract; it would need feature storage, offline evaluation and drift
  monitoring.
- **No event stream.** Other systems learn about transfers only through the API. A
  transactional outbox table published to Kafka would give exactly-once handoff
  without dual writes.
- **One database.** The ledger grows forever in one table. At scale: partition
  `ledger_entries` by time or account range, keep balances as the cache they already
  are, and archive closed partitions.
- **Hot accounts serialize.** Every transfer into one account takes its row lock (see
  Performance). Split very busy accounts into sub-accounts or credit them
  asynchronously.
- **Single region.** No multi-region failover; the design assumes one primary
  PostgreSQL.
- **Rate limits are global settings.** Per-tenant or per-plan quotas would need a quota
  table and a cache in front of it.
- **Redis outages cost latency.** Every Redis call fails open after
  `REDIS_SOCKET_TIMEOUT_SECONDS`, so a transfer during an outage can take several times
  that timeout. A circuit breaker would skip Redis after the first failures.
- **Small password list.** The common-password check uses an embedded list of a few
  hundred entries. A production system would check a breached-password corpus (for
  example the k-anonymity range API of Have I Been Pwned).
- **Distributed guessing.** Login lockout is per email and IP pair; a botnet spreading
  guesses for one email across many IPs is only slowed by the per-IP limits. A
  per-account counter with CAPTCHA or step-up verification would close that gap.
- **No account recovery or second factor.** There is no password reset, no email
  verification and no MFA: registration only checks the password policy, and a lost
  password cannot be recovered through the API. A real deployment would add verified
  email, reset tokens with short expiry, and TOTP or WebAuthn.
- **No real money rails.** Money enters only through admin deposits, which are simulated
  top-ups from the per-currency treasury account; there are no payouts and no bank or
  card integration. Connecting rails would mean settlement files or PSP callbacks
  reconciled against the ledger.
- **Refresh token readable by scripts.** The web console keeps the refresh token in
  `sessionStorage`, so an XSS flaw could read it; the CSP and token rotation limit the
  damage. An `HttpOnly` cookie for the refresh endpoint needs API changes (ADR 0026).
- **Web console gaps.** The API has no endpoint that lists all accounts or names a
  recipient, so the admin console looks accounts up by id and transfers address
  recipients by account id.
- **No notifications or webhooks.** Clients learn about FLAGGED, approved, rejected or
  expired transfers only by polling `GET /transfers/{id}`. Signed webhooks fed from the
  outbox mentioned above would push these state changes.

## License

[MIT](LICENSE)
