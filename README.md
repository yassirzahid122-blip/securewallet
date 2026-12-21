# SecureWallet

[![CI](https://github.com/yassirzahid122-blip/securewallet/actions/workflows/ci.yml/badge.svg)](https://github.com/yassirzahid122-blip/securewallet/actions/workflows/ci.yml)

A wallet and payments REST API in Python, built to be hard to break: no double charges,
no lost or invented money under heavy concurrency, and the security a real payments
service needs. On top of it, a web app for an invented demo bank, **Atlas Savings &
Trust**: checking and savings accounts, transfers, mobile check deposits and help, in
English, French and Arabic.

![Demo: Ali sends 250 MAD to Sara, deposits a check, the bank approves it, and Ali's open page shows the news at once](docs/images/demo.gif)

**Stack:** Python 3.12, FastAPI, PostgreSQL 17, SQLAlchemy 2, Alembic, Redis, pytest with
Testcontainers, k6, Docker Compose, GitHub Actions. Web app: React 19, TypeScript, Vite, Vitest.

| In numbers | |
| --- | --- |
| Transfers fired at the same moment, money lost or created | 500, **0 centimes** in every run |
| Tests, run on every push | **336** for the API, against real PostgreSQL and Redis; **153** for the web app, plus a Playwright end-to-end story |
| OWASP API Security Top 10 (2023) risks reviewed | **10 / 10** |
| Checks on every push | Ruff, mypy strict, Bandit, pip-audit, pytest; TypeScript, Vitest, npm audit |

**Contents:** [What it does](#what-it-does) · [Run it](#run-it) ·
[Try it in two minutes](#try-it-in-two-minutes) · [Web app](#web-app) · [Architecture](#architecture) ·
[API examples](#api-examples) · [How it's tested](#how-its-tested) ·
[Design notes](docs/design-notes.md)

## What it does

- **Double-entry ledger.** Balances are never stored: they're computed from ledger rows.
  Every transfer writes two rows that sum to zero, and the database refuses to update
  or delete them. Amounts are integer centimes (MAD), never floats.
- **Safe under concurrency.** A transfer locks both wallets in a fixed order (lowest id
  first) inside one transaction, so two opposite transfers can't deadlock or overspend.
- **No double charges.** Every money request carries an `Idempotency-Key`; a retry gets
  the saved answer instead of paying again.
- **Accounts and sessions.** Argon2 password hashes, short-lived JWT access tokens,
  refresh tokens that rotate (reusing an old one ends every session), and TOTP two-factor
  login.
- **Abuse protection.** Redis rate limits per IP and per user, account lockout after
  5 wrong passwords, and fraud rules that raise alerts for an admin to review.
- **Audit and ownership.** An insert-only audit log, and every endpoint checks that you
  own the wallet you touch (someone else's wallet answers 404, as if it didn't exist).
- **Several accounts.** Up to five per person, checking or savings, each with a name.
  Money moves between them through the same ledger, locks and idempotency as any payment.
- **Mobile check deposits.** Photos of both sides are decoded and saved again as fresh
  JPEGs (a fake image is refused, phone GPS data is dropped, decompression bombs are
  blocked). The check stays pending until an admin approves it, and approval locks the
  check's row, so two admins clicking at once credit it once.
- **Secure messages** between a customer and the bank, answered by an admin.
- **Daily sending limit.** Each account can send up to 20,000 MAD to other people in any
  24 hours (an admin can change it). It's checked under the wallet lock, so payments sent
  in parallel can't slip past it together.
- **Saved payees, money requests and scheduled transfers.** Ask someone for money and they
  pay it once (the request row is locked while paying). A worker pays scheduled transfers
  once, weekly or monthly; a unique (schedule, date) row means a date is never paid twice,
  even by two workers at once.
- **Virtual debit cards** per checking account: freeze, a per-payment limit, and simulated
  card payments. Only the last four digits are stored.
- **Savings goals, spending insights and monthly PDF statements,** all worked out from the
  ledger.

## Run it

You need Docker. Once, copy the settings file and fill in three values (the file says
how to generate each):

```powershell
Copy-Item .env.example .env
```

In `.env`, set `POSTGRES_PASSWORD`, `JWT_SECRET` and `TOTP_ENCRYPTION_KEY`. If a local
PostgreSQL already uses port 5432, also set `POSTGRES_PORT=5433`. Then:

```powershell
docker compose up
```

The API is at http://localhost:8000, and the interactive Swagger page at
http://localhost:8000/docs. A `worker` container runs next to it and pays scheduled
transfers when they're due (it checks every minute).

Monitoring comes up too. Grafana is at http://localhost:3000 and opens on the
**SecureWallet** dashboard: requests and response times by route, errors by status, money
moved, fraud alerts, checks reviewed, failed logins and open live streams. Prometheus
(http://localhost:9090) collects the numbers from the API's `/metrics` every 5 seconds.
`/metrics` exists only with `METRICS_ENABLED=true`, which Compose sets and production
doesn't.

Support staff answer customers' messages and can't touch checks, fraud alerts or
accounts. To make a registered user support staff (they log in with 2FA, like admins):

```powershell
docker compose exec api python -m app.cli make-support someone@example.com
```

## Try it in two minutes

In a second terminal, create five demo users with names and three months of history
(salaries, rent, monthly savings and everyday payments between friends, each with a note):

```powershell
docker compose exec api python -m app.cli seed-demo
```

```text
Demo users created:
  demo-ali@example.com     checking wallet 2         25,728.50 MAD
  demo-ali@example.com     savings  wallet 3          6,000.00 MAD
  demo-sara@example.com    checking wallet 4         16,172.75 MAD
  demo-sara@example.com    savings  wallet 5          4,500.00 MAD
  ...
Password for all of them: demo-password-123
```

Each person has an "Everyday" checking account and a savings account with a goal, and Ali
has a check waiting for review. Your wallet numbers will differ. Then, in
[Swagger](http://localhost:8000/docs):

1. Click **Authorize**, enter `demo-ali@example.com` and `demo-password-123`, then
   **Authorize** again.
2. `GET /wallets` shows Ali's two accounts and their balances, in centimes (`2572850`); `GET /wallets/{wallet_id}/history`
   shows his salaries and payments, each with a note and the other person's short name ("Sara B.").
3. `POST /transfers` with an `Idempotency-Key` (any UUID) sends money to Sara's wallet.
   Send it again with the same key: same answer, no second payment.
4. Try Sara's wallet id in `GET /wallets/{wallet_id}`: 404, because it isn't Ali's.

The seed refuses to run when `APP_ENV=production`, since the demo password is public.
Running it twice changes nothing. The payments go through the normal services, so they
have real ledger entries; only their dates are set in the past, through a parameter no
API route accepts. A fixed random seed gives the same history on every machine. If you
seeded an older version, `docker compose down -v` deletes the local data so you can seed
again.

![The Swagger page listing all endpoints](docs/images/swagger.png)

## Web app

A React app on top of the API for **Atlas Savings & Trust**, an invented demo bank (no real
bank, no real money):

- **Dashboard:** the total across all your accounts with a 30-day chart, each account with
  its balance, recent activity from all of them, checks being reviewed, and a button that
  hides every amount. Open a new checking or savings account from here.
- **Account pages:** one per account, with its activity, search, filters, a CSV export,
  monthly PDF statements, the daily limit left, a savings goal on savings accounts, and a
  details panel per movement with a receipt you can print or save as PDF.
- **Payments:** money requests (ask, pay, decline, cancel), scheduled transfers, and saved
  payees, who also appear first on the transfer page.
- **Cards:** a virtual debit card per checking account, a freeze switch, a per-payment
  limit, and a demo shop payment to try them.
- **Insights:** a month's money in and out, and where it went by category.
- **Transfer in three steps:** from any account, to one of your own or to someone else's
  account number; the review shows whose account it is ("Sara B.") before money moves.
- **Deposit a check:** the amount and a photo of each side (on a phone, the camera opens),
  then follow it from "Being reviewed" to "Approved".
- **Help:** instant answers to common questions, written in the app (no AI, nothing sent
  anywhere), and secure messages with the bank when they're not enough.
- **Settings:** your name, two-factor login, password and recent sign-ins.
- **Bank admin:** fraud alerts, check reviews with both photos, customer messages, and
  each account's daily limit.
- **Three languages:** English, French and Arabic, right to left, with amounts and dates
  written the way each one writes them (1,234.50 / 1 234,50 / 1.234,50 MAD).
  Light and dark themes; it works on a phone too.
It needs [Node.js](https://nodejs.org/) 22.12 or later. With the API running:

```powershell
npm --prefix frontend install
```

```powershell
npm --prefix frontend run dev
```

Open http://localhost:5173 and log in as `demo-ali@example.com`.

| | |
| --- | --- |
| ![Dashboard](docs/images/screens/dashboard.png) **Dashboard** | ![Account](docs/images/screens/account.png) **Account page** |
| ![Receipt](docs/images/screens/receipt.png) **A movement's receipt** | ![Transfer review](docs/images/screens/transfer-review.png) **Transfer: the review shows whose account it is** |
| ![Requests](docs/images/screens/payments-requests.png) **Money requests** | ![Scheduled transfers](docs/images/screens/payments-scheduled.png) **Scheduled transfers** |
| ![Payees](docs/images/screens/payments-payees.png) **Saved payees** | ![Cards](docs/images/screens/cards.png) **Virtual cards** |
| ![Insights](docs/images/screens/insights.png) **Insights** | ![Deposit](docs/images/screens/deposit.png) **Deposit a check** |
| ![Help](docs/images/screens/help.png) **Built-in help** | ![Messages](docs/images/screens/help-messages.png) **Messages with the bank** |
| ![Settings](docs/images/screens/settings.png) **Settings** | ![Login](docs/images/screens/login.png) **Log in** |
| ![Admin alerts](docs/images/screens/admin-alerts.png) **Bank admin: fraud alerts** | ![Admin checks](docs/images/screens/admin-checks.png) **Bank admin: check reviews** |
| ![Admin messages](docs/images/screens/admin-messages.png) **Bank admin: answering customers** | ![Admin limits](docs/images/screens/admin-limits.png) **Bank admin: daily limits** |
| ![Arabic dashboard](docs/images/screens/dashboard-arabic.png) **In Arabic, right to left** | ![Dark dashboard](docs/images/screens/dashboard-dark.png) **Dark theme** |

<img src="docs/images/screens/phone.png" alt="The dashboard on a phone" width="260">

These pictures and the GIF are made by a script, so they're redone after any change to
the screens: `npm --prefix frontend run screenshots` against an API on its own database
(steps in `frontend/e2e/README.md`), then `uv run python scripts/make_demo_gif.py`.

- **No token is readable by scripts.** The access token stays in memory and the refresh
  token in an HttpOnly, SameSite=Strict cookie, never in `localStorage`, so a script
  injected into the page can't steal either. Reloading the page keeps you logged in.
- **One refresh at a time.** When the 15-minute access token expires, parallel requests
  wait for a single refresh. Two refreshes would reuse one refresh token, and the API
  treats that as theft and ends every session.
- **One Idempotency-Key per payment.** Pressing Send again after a timeout reuses the
  key, so the API replays the first answer instead of paying twice.
- **Amounts are parsed as text into integer centimes**, never through floating point.
- **The 2FA QR code is shown as an image** (`<img src="data:image/svg+xml,...">`), not
  inserted into the page, so any script inside the SVG can't run.
- **The CSV statement can't run formulas.** Notes are typed by other people, so a cell
  that starts with `=`, `+`, `-` or `@` gets an apostrophe in front, which spreadsheets
  show as text (CSV injection, OWASP).
- **The name check shows only "Sara B."**, never an email, and the API rate-limits it
  per user so it can't be used to collect everyone's name.
- The dev server forwards `/api` to the API, so the browser sees one origin and the API
  needs no CORS settings.

## Scripted walkthrough

With the stack running, this script creates two fresh users, Ali and Sara, and walks
through the main features (it needs [uv](https://docs.astral.sh/uv/)):

```powershell
uv run python scripts/demo.py
```

A real run, unedited (Dec 18, 2026):

```text
Ali (ali-e7b652@example.com) has wallet 858 with 10,000.00 MAD.
Sara (sara-e7b652@example.com) has wallet 859, empty.

1. A transfer, and the same request sent twice
   Ali sends 250.00 MAD                                         201, transfer 8333
   the client retries with the same Idempotency-Key             201, transfer 8333
   Sara's balance (charged once, not twice)                     250.00 MAD
2. Money that isn't there, and wallets that aren't yours
   Sara (250.00 MAD) sends 1,000.00 MAD                         409 insufficient_funds
   Sara reads Ali's wallet                                      404 wallet_not_found
   Sara sends from Ali's wallet                                 404 wallet_not_found
3. Ten transfers at the same moment, in both directions
   status codes                                                 [201, 201, 201, 201, 201, 201, 201, 201, 201, 201]
   money in both wallets, before and after                      10,000.00 MAD -> 10,000.00 MAD
4. A large transfer goes through; the fraud rules watch it instead of blocking it
   Ali sends 6,000.00 MAD                                       201
5. Someone guesses Sara's password
   5 wrong passwords                                            [401, 401, 401, 401, 401]
   then the right password (locked: same answer as a wrong one) 401 invalid_credentials

Final balances (computed from the ledger):
   Ali                                                          3,725.00 MAD
   Sara                                                         6,275.00 MAD
   total, same as the deposit                                   10,000.00 MAD
```

## Architecture

```mermaid
flowchart LR
    client[Client or Swagger] --> mw
    subgraph api[FastAPI app]
        mw[Middleware<br/>request id, JSON logs,<br/>security headers] --> routes[Routers<br/>app/api]
        routes --> deps[Dependencies<br/>JWT user, rate limits,<br/>Idempotency-Key]
        routes --> services[Services<br/>app/services]
        services --> repos[Repositories<br/>app/repositories]
    end
    deps --> redis[(Redis<br/>rate-limit counters)]
    repos --> pg[(PostgreSQL<br/>ledger, users, audit log)]
```

- **Routers** handle HTTP only: validate the body, check the caller, return a status.
- **Services** hold the rules (a transfer, a login, a fraud check) and own the database
  transaction, so each operation commits or rolls back as a whole.
- **Repositories** are the queries: locking wallets, summing the ledger.
- **PostgreSQL is the source of truth.** Triggers keep the ledger and audit log
  insert-only, and constraints refuse bad amounts. Redis only holds rate-limit counters;
  if it goes down, requests still go through and the lockout in PostgreSQL still works.

```text
app/
  api/            routers, auth dependencies, idempotency, errors, security headers
  services/       transfers, ledger, wallets, auth, two_factor, fraud, admin, demo,
                  payees, schedules, requests, cards, insights, statements
  repositories/   wallet locks and balances, user queries
  models/         SQLAlchemy tables
  security/       Argon2 passwords, JWTs, TOTP, audit log, rate limits, client IP
  cli.py          make-admin, seed-demo and run-scheduled (the worker), kept off the
                  HTTP API on purpose
migrations/       Alembic, including the insert-only triggers
tests/unit        no database
tests/integration real PostgreSQL 17 and Redis 8 in Testcontainers
tests/load        the k6 script
frontend/         the React web app and its tests
```

**Data model:** `users` own `wallets` (one per currency). A `transfers` row records a
movement and has exactly two `ledger_entries` that sum to 0. Around them:
`idempotency_keys`, `refresh_tokens`, `audit_log`, `user_devices` and `fraud_alerts`.
Why it's built this way is in the [design notes](docs/design-notes.md).

## API examples

Real requests and responses from the running stack, with `curl` (on Windows PowerShell,
type `curl.exe`). Amounts are integer centimes: `12550` is 125.50 MAD.

**Register and log in.** Login is a form post, as OAuth2 expects:

```bash
curl -X POST localhost:8000/auth/register -H "Content-Type: application/json" \
  -d '{"email": "you@example.com", "password": "a-long-password-123"}'
# 201 {"id":863,"email":"you@example.com","two_factor_enabled":false}

curl -X POST localhost:8000/auth/login -d "username=you@example.com&password=a-long-password-123"
# 200 {"access_token":"eyJhbGciOi...","refresh_token":"UFs0rgCum3...","token_type":"bearer","expires_in":900}
```

**Open a wallet and add money.** Deposits are simulated; money arrives from a system
wallet. Every money request needs an `Idempotency-Key`:

```bash
curl -X POST localhost:8000/wallets -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" -d '{"currency": "MAD"}'
# 201 {"id":862,"currency":"MAD","status":"active","balance":0}

curl -X POST localhost:8000/wallets/862/deposits -H "Authorization: Bearer $TOKEN" \
  -H "Idempotency-Key: 6f1c2a9e-0d4b-4c51-9a57-3e8d2f7b1c40" \
  -H "Content-Type: application/json" -d '{"amount": 50000}'
# 201 {"id":8350,"kind":"deposit","from_wallet_id":1,"to_wallet_id":862,"amount":50000,"status":"completed",...}
```

**Send money.** Sending the same request again with the same key returns this same
answer and moves nothing:

```bash
curl -X POST localhost:8000/transfers -H "Authorization: Bearer $TOKEN" \
  -H "Idempotency-Key: 0b7e4d1a-8c3f-4e2b-a6d9-5f1e2c3b4a70" \
  -H "Content-Type: application/json" \
  -d '{"from_wallet_id": 862, "to_wallet_id": 861, "amount": 12550}'
# 201 {"id":8351,"kind":"transfer","from_wallet_id":862,"to_wallet_id":861,"amount":12550,"status":"completed",...}
```

**Balance and history**, both computed from the ledger:

```bash
curl localhost:8000/wallets/862 -H "Authorization: Bearer $TOKEN"
# 200 {"id":862,"currency":"MAD","status":"active","balance":37450}

curl localhost:8000/wallets/862/history -H "Authorization: Bearer $TOKEN"
# 200 [{"entry_id":16701,"transfer_id":8351,"kind":"transfer_out","amount":-12550,"counterparty_wallet_id":861,...},
#      {"entry_id":16700,"transfer_id":8350,"kind":"deposit","amount":50000,"counterparty_wallet_id":null,...}]
```

**Errors** all have the same shape, with an id to find the request in the logs:

```json
{"error": {"code": "insufficient_funds", "message": "Insufficient funds",
           "request_id": "1b78bd1f91eb46d1a08e79e690a34fa8"}}
```

Two-factor login, refresh, logout and the admin routes are described in Swagger.

## How it's tested

Every push runs the [CI pipeline](.github/workflows/ci.yml): Ruff (style and security
rules), mypy in strict mode, Bandit, pip-audit on the locked dependencies, and the tests.

```powershell
uv run pytest
```

| Tests | What they prove |
| --- | --- |
| 102 unit tests | Ledger entries, amount validation, password hashing, JWTs, TOTP, short names, client IP, security headers, settings, schedule dates, spending categories |
| 200 integration tests, real PostgreSQL and Redis | Transfers and notes, several accounts, check deposits (fake images, duplicates, two approvals at once), messages, idempotency, ownership (404 on others' wallets), the recipient name check, 2FA, sessions and token reuse, lockout, rate limits, audit log and sign-in activity, fraud alerts, admin routes, demo seed, daily limits, payees, scheduled transfers, money requests, savings goals, cards, insights, PDF statements |
| Concurrency tests | 200 transfers at once from one wallet never overdraw; 200 opposite transfers never deadlock; one key sent 20 times at once pays once; 10 parallel payments against the daily limit let exactly 6 through; 4 workers on 10 due schedules pay each once; one request paid 5 times at once is paid once |
| Property test | Random deposits and transfers: the ledger always sums to what was deposited |

**Load test** ([k6 script](tests/load/transfers.js)): 500 transfers between 50 wallets
fired at the same moment, plus retries, on a laptop. Full results in
[docs/load-test-results.md](docs/load-test-results.md).

| Run | Transfers/s | p95 latency | Balance errors |
| --- | ---: | ---: | ---: |
| Phase 2: ledger, locks and idempotency, 4 workers (best of 3) | 117 | 4.51 s | **0** |
| Phase 3: plus audit log, rate limits and fraud rules (3 runs) | 77–85 | 6.46–6.76 s | **0** |

The latency is high on purpose: 500 transfers arrive in the same instant and many
touch the same wallets, so they wait in line for the row locks. The point of the test
is that money stays exact under that pressure.

**Security:** the OWASP API Security Top 10 (2023), risk by risk, with the tests that
cover each, in [docs/owasp-review.md](docs/owasp-review.md).

**Deployment:** the production image (`Dockerfile`) is small and runs as a non-root
user. A guide to hosting it for free is in [docs/deploy.md](docs/deploy.md); it isn't
deployed right now.
