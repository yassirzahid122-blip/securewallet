# SecureWallet

[![CI](https://github.com/yassirzahid122-blip/securewallet/actions/workflows/ci.yml/badge.svg)](https://github.com/yassirzahid122-blip/securewallet/actions/workflows/ci.yml)

A wallet and payments REST API in Python, built to be hard to break: no double charges,
no lost or invented money under heavy concurrency, and the security a real payments
service needs.

**Stack:** Python 3.12, FastAPI, PostgreSQL 17, SQLAlchemy 2, Alembic, Redis, pytest with
Testcontainers, k6, Docker Compose, GitHub Actions.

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
  login. Large transfers need a fresh 2FA code.
- **Abuse protection.** Redis rate limits per IP and per user, account lockout after
  5 wrong passwords, and fraud rules that raise alerts for an admin to review.
- **Audit and ownership.** An insert-only audit log, and every endpoint checks that you
  own the wallet you touch (someone else's wallet answers 404, as if it didn't exist).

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
http://localhost:8000/docs.

![The Swagger page listing all endpoints](docs/images/swagger.png)

## Two-minute demo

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
4. Large transfers (5,000.00 MAD or more) need a 2FA code
   Ali sends 6,000.00 MAD, no 2FA set up                        403 two_factor_setup_required
   Ali turns on 2FA with a code from his app                    204
   Ali sends 6,000.00 MAD without a code                        403 two_factor_code_required
   (that code is now used up, so waiting 18 s for the next one)
   Ali sends 6,000.00 MAD with a fresh code                     201
   a copied request reuses that code                            403 invalid_two_factor_code
5. Someone guesses Sara's password
   5 wrong passwords                                            [401, 401, 401, 401, 401]
   then the right password (locked: same answer as a wrong one) 401 invalid_credentials

Final balances (computed from the ledger):
   Ali                                                          3,725.00 MAD
   Sara                                                         6,275.00 MAD
   total, same as the deposit                                   10,000.00 MAD
```

## How it's checked

Every push runs the [CI pipeline](.github/workflows/ci.yml): Ruff (style and security
rules), mypy in strict mode, Bandit, pip-audit on the locked dependencies, and the
189 tests against a real PostgreSQL and Redis started by Testcontainers.

```powershell
uv run pytest
```

- **Load test:** 500 transfers fired at the same moment with k6, with 0 balance errors
  in every run, up to 117 transfers/s. See [docs/load-test-results.md](docs/load-test-results.md).
- **Security review:** the OWASP API Security Top 10 (2023), risk by risk, in
  [docs/owasp-review.md](docs/owasp-review.md).
- **Deployment:** the production image (`Dockerfile`) is small and runs as a non-root
  user. A guide to hosting it for free is in [docs/deploy.md](docs/deploy.md); it isn't
  deployed right now.
