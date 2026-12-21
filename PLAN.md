# SecureWallet project plan

Dec 16, 2026 · Yassir Zahid · [Live version](https://claude.ai/artifact/W94TpZ38A9AFbn7V8iyHrG)

## Goal

Build SecureWallet, a wallet and payments API in Python that keeps money correct and secure, in about 8 weeks at 10–15 hours a week.

- **What it does:** users open wallets, deposit money, send money to each other and see their history.
- **What makes it stand out:** a double-entry ledger, safe handling of simultaneous transfers and retried requests, and a real security layer (two-factor login, rate limiting, audit log, fraud alerts).
- **Why it fits the CV:** it proves the Python skill listed on the CV, puts the Google Cybersecurity and CompTIA Security+ certificates into practice, and shows a second language beside Java.
- **Who it is for:** payment processors, banks and consulting firms in Casablanca, where money must be both correct and secure.

Scope is the API first. A small React frontend is an optional last phase.

## Tech stack

Every tool below is free and widely used in Python backend jobs.

| Layer | Tool | What it does here |
| --- | --- | --- |
| Language | Python 3.12+ | The whole backend |
| Package manager | uv | Installs libraries and runs the app |
| Web framework | FastAPI + Pydantic | REST API, input validation, automatic Swagger docs |
| Database | PostgreSQL | Wallets, ledger, users, audit log |
| Database access | SQLAlchemy 2.0 + Alembic | Queries, transactions, row locks, schema migrations |
| Passwords | pwdlib with Argon2 | Password hashing (FastAPI's current recommendation) |
| Tokens | PyJWT | Short-lived access tokens + refresh tokens |
| Two-factor login | pyotp + qrcode | Codes from an authenticator app |
| Cache and limits | Redis | Rate limiting, login lockout, idempotency keys |
| Tests | pytest + Testcontainers + httpx | Unit tests and tests against a real PostgreSQL |
| Load test | k6 | Hundreds of simultaneous transfers |
| Security scans | Bandit + pip-audit | Unsafe code patterns and vulnerable libraries |
| Code quality | Ruff + mypy | Style, bugs and type checks |
| Delivery | Docker Compose + GitHub Actions | One-command setup and tests on every push |

## Architecture and data model

One FastAPI service in layers, so each part is easy to test and explain: routers take requests, services hold the money rules, repositories talk to PostgreSQL.

```
securewallet/
├── app/
│   ├── main.py            # creates the FastAPI app
│   ├── config.py          # settings from environment variables
│   ├── api/               # routers: auth, wallets, transfers, admin
│   ├── services/          # ledger, transfers, auth, 2FA, fraud rules
│   ├── repositories/      # database queries
│   ├── models/            # SQLAlchemy tables
│   ├── schemas/           # Pydantic request and response models
│   └── security/          # tokens, password hashing, rate limits, audit log
├── migrations/            # Alembic
├── tests/                 # unit/, integration/, load/ (k6)
├── docs/                  # OWASP review, design notes, screenshots
├── docker-compose.yml
└── pyproject.toml
```

A transfer always runs the same way:

1. The client sends `POST /transfers` with a token and an `Idempotency-Key` header.
2. The API checks the token, the rate limit and the request body.
3. If that idempotency key was already used, it returns the saved response and stops.
4. In one database transaction it locks both wallets (always in the same order, to avoid deadlocks), checks the balance, writes the transfer and its two ledger entries, and saves the idempotency key.
5. After the commit, it writes the audit log entry and runs the fraud rules.

**Tables**

| Table | Holds | Key rule |
| --- | --- | --- |
| users | email, password hash, 2FA secret, failed logins, locked until | Password stored only as an Argon2 hash |
| wallets | owner, currency (MAD), type (checking or savings), nickname, status | Up to 5 accounts per user |
| checks | account, amount, front and back photos, status, reviewer | Approving one writes its deposit to the ledger once, under a row lock |
| messages | customer, author, text, time | A customer sees only their own conversation with the bank |
| transfers | from wallet, to wallet, amount, status, created at | Amount is a whole number of centimes, never a float |
| ledger\_entries | wallet, transfer, amount (+ or −) | Every transfer writes two entries that sum to 0; rows are never edited |
| idempotency\_keys | key, user, request hash, saved response | Same key + same request returns the first response |
| refresh\_tokens | user, token hash, expires at, revoked | Revoked on logout and password change |
| audit\_log | who, action, IP, time, details | Insert only: the app's database user cannot update or delete it |
| fraud\_alerts | wallet, rule triggered, time, reviewed | Created by the fraud rules, reviewed by an admin |

A wallet's balance is the sum of its ledger entries. It can be cached in the wallets table, but the ledger is always the source of truth.

## Phases

Six phases, each ending in something that works and is pushed to GitHub, so the project is showable at any point.

### Phase 0 — Setup (week 1, first days)

- [x] Create the GitHub repo, `pyproject.toml` with uv, and the folder structure above
- [x] Docker Compose with PostgreSQL and Redis
- [x] FastAPI app with a `/health` endpoint, settings from environment variables
- [x] Alembic connected, Ruff and pytest running

Done when `docker compose up` starts everything and `/docs` shows Swagger.

### Phase 1 — Accounts and ledger (weeks 1–2)

- [x] Register and log in (Argon2 hashing, 15-minute access tokens, refresh tokens)
- [x] Create a wallet, deposit (simulated, no real bank), view balance and history
- [x] Transfers between wallets with the double-entry ledger, amounts in centimes
- [x] Row locks in a fixed order; insufficient funds and same-wallet transfers rejected
- [x] Unit tests for the ledger rules, integration tests with Testcontainers

Done when a test proves that after any set of transfers the ledger sums to the total deposited.

### Phase 2 — Reliability (week 3)

- [x] `Idempotency-Key` on deposits and transfers, stored with the response
- [x] Concurrency test: 200 transfers at once from the same wallet, balance never negative
- [x] k6 load test: 500 simultaneous transfers, record requests per second and error count
- [x] Consistent JSON errors and request IDs in the logs

Done when the load test shows zero balance errors and you have written down the real numbers.

### Phase 3 — Security (weeks 4–5)

- [x] Two-factor login with pyotp: QR code setup, codes required at login and for large transfers
- [x] Rate limits in Redis (login, transfers) and account lockout after 5 failed logins
- [x] Refresh token rotation and revocation on logout and password change
- [x] Audit log for logins, transfers and settings changes, insert-only at the database level
- [x] Fraud rules: more than 5 transfers a minute, a transfer far above the user's usual amount, a new device followed by a large transfer
- [x] Admin endpoints to review alerts and freeze a wallet, with role checks
- [x] `docs/owasp-review.md`: each of the OWASP API Security Top 10 risks and how the app handles it

Done when tests show: a user cannot read another user's wallet, a brute-force login is locked, and a burst of transfers creates an alert.

### Phase 4 — Delivery (week 6)

- [x] GitHub Actions: Ruff, mypy, pytest, Bandit and pip-audit on every push
- [x] Production Dockerfile (non-root user, small image)
- [x] Runs with one command (`docker compose up`) and a README with a live demo run;
  hosting dropped to avoid paid-card and account setup (deploy script and guide kept, switched off)

Done when every push runs the pipeline green and a fresh clone runs with one command, with the demo in the README.

### Phase 5 — Documentation (week 7)

- [x] README: what it does, architecture, how to run, API examples, test and load-test results
- [x] Short design notes: why double-entry, why idempotency keys, how locks avoid deadlocks
- [x] Seed script with demo users so a recruiter can try it in 2 minutes

### Phase 6 — Optional frontend (week 8+)

- [x] Small React app: login with 2FA, wallet balance, send money, history, admin alerts page

### Phase 7 — Banking features (after Phase 6)

The web app becomes a demo bank, **Atlas Savings & Trust** (an invented name, marked as a demo; the project stays SecureWallet).

- [x] Several accounts per user (up to 5): checking or savings, each with a nickname; money moves between your own accounts with the same ledger and locks
- [x] Mobile check deposit: front and back photos and the amount; the money stays pending until an admin approves the check, and an approval credits it exactly once
- [x] Secure messages with the bank: a user writes to the bank, an admin answers
- [x] Built-in help (no AI): answers to common questions, and a hand-off to a message when it can't help
- [x] Web app: dashboard across all accounts, account pages, Transfer, Deposit a check, Help, Settings (replacing the Security tab, no 2FA card on the home); admin pages for check reviews and messages

Done when tests show: a check is credited once even when two admins approve it at the same moment, nobody can see another user's check photos or messages, a file that isn't a JPEG or PNG is refused, and the ledger still sums to the total deposited.

Later change: transfers of 5,000 MAD or more no longer need a 2FA code, and customers no longer see two-factor login in Settings (admins still need it). Phase 8 adds a daily sending limit in its place.

### Phase 8 — Money features

- [x] Daily sending limit per account (20,000 MAD to other people by default, changed only by an admin), checked under the wallet lock
- [x] Saved payees with nicknames ("Mom", "Landlord"), one per account number
- [x] Scheduled and recurring transfers (once, weekly or monthly), run by a worker; a run that is retried or runs twice pays once
- [x] Money requests: ask someone for an amount, they pay or decline it in one step, a request is paid once
- [x] Savings goals: a target amount and date on a savings account, with progress from the ledger
- [x] Virtual debit card per checking account: freeze and unfreeze, a per-payment limit, and simulated card payments checked under the wallet lock
- [x] Spending insights: this month's money out grouped by category, from notes and counterparties
- [x] Monthly PDF statement per account, with opening and closing balances from the ledger
- [x] Web app screens for all of the above

Done when tests show: two runs of the same scheduled transfer at the same moment pay once, a payment that would pass the daily limit is refused even when sent in parallel, a request can't be paid twice, a frozen card blocks payments, and the ledger still sums to the total deposited.

### Phase 9 — Platform

- [x] Refresh token in an HttpOnly, Secure, SameSite cookie, so a reload keeps you logged in and scripts still can't read the token
- [x] Live updates with Server-Sent Events and Redis pub/sub, and a notification bell (check reviewed, message answered, money received, request paid)
- [x] A support role: reads and answers messages, can't approve checks or freeze accounts
- [x] Prometheus metrics and a Grafana dashboard in Docker Compose
- [x] End-to-end tests with Playwright in CI: log in, move money, deposit a check, approve it as admin

Done when: a reload keeps the session, a check approval reaches the customer's open page within 2 seconds without a refresh, support gets 403 on check and fraud routes, and the end-to-end tests pass in CI.

### Phase 10 — Polish and delivery

- [x] Arabic (right to left) and French, with English as the default
- [x] Desktop screenshots of every screen and a short GIF of the demo in the README
- [ ] Live demo online on free hosting with no card (skipped by choice: the README's GIF, screenshots and two-minute local setup show the app; docs/deploy.md keeps the no-card plan)
- [x] Public repo (Yassir); leaked tokens not revoked, by choice (Yassir)

## Timeline

| Week | Phase |
| --- | --- |
| 1 | 0 · Setup (first days), then 1 · Accounts and ledger |
| 2 | 1 · Accounts and ledger |
| 3 | 2 · Reliability |
| 4–5 | 3 · Security |
| 6 | 4 · Delivery |
| 7 | 5 · Documentation |
| 8+ | 6 · Frontend (optional) |

Security gets the most time because it is what sets this project apart. If a week slips, push the optional frontend, never the tests.

## Finish line and CV

The project goes on the CV when all of these are true:

- [ ] Public repo with a README a recruiter understands in 1 minute, running with one command
- [ ] CI pipeline green, with tests, Bandit and pip-audit
- [ ] Load-test numbers recorded from your own run
- [ ] OWASP review written
- [ ] You can explain every part without looking at the code

**CV entry** (replace the numbers in brackets with your real results):

> **SecureWallet – Secure Payments API** | Personal project
>
> - Built a wallet and payments REST API (**Python, FastAPI, PostgreSQL, Redis**) with a double-entry ledger and amounts stored in integer centimes.
> - Prevented double charges and race conditions with idempotency keys and row-level locking; load-tested at \[500\] concurrent transfers with zero balance errors.
> - Implemented two-factor authentication (TOTP), Argon2 password hashing, token rotation, rate limiting and an insert-only audit log.
> - Added rule-based fraud alerts and documented the API against the OWASP API Security Top 10.
> - Set up CI with GitHub Actions (pytest, Testcontainers, Bandit, pip-audit) and deployed with Docker.

**Questions to be ready for in interviews**

- Why store money as integers and not floats?
- What happens if two transfers leave the same wallet at the same moment?
- How does an idempotency key stop a double charge when the network times out?
- Why lock wallets in a fixed order?
- Why is the balance calculated from the ledger instead of edited directly?
- How does TOTP work, and where is the 2FA secret stored?
- Which OWASP API risk was hardest to handle, and how did you test it?
