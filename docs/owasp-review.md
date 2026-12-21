# OWASP API Security Top 10 review

How SecureWallet handles each risk of the [OWASP API Security Top 10, 2023 edition](https://owasp.org/API-Security/editions/2023/en/0x11-t10/), the latest one. For each risk:

- what the risk is, in one line
- what the app does about it
- the tests that prove it
- what is still open

The open points are written down on purpose: a review that finds nothing is usually a review nobody did.

Reviewed at the end of Phase 3 (Dec 16, 2026).

| # | Risk | Status |
| --- | --- | --- |
| API1 | Broken Object Level Authorization | Handled, tested |
| API2 | Broken Authentication | Handled, tested |
| API3 | Broken Object Property Level Authorization | Handled, tested |
| API4 | Unrestricted Resource Consumption | Mostly handled; body size limit left to the proxy |
| API5 | Broken Function Level Authorization | Handled, tested |
| API6 | Unrestricted Access to Sensitive Business Flows | Handled for payments; sign-up has no CAPTCHA or email check |
| API7 | Server Side Request Forgery | Not exposed: the API fetches no URLs |
| API8 | Security Misconfiguration | Handled, tested; Swagger public on purpose |
| API9 | Improper Inventory Management | Handled for one version; no versioning yet |
| API10 | Unsafe Consumption of APIs | Not exposed: no third-party APIs; dependencies pinned |

---

## API1 · Broken Object Level Authorization (BOLA)

**Risk:** a user changes an id in a URL or body (`/wallets/42`) and reaches someone else's data. This is the most common API flaw.

**What the app does:**
- Every wallet route and every transfer loads the wallet through `wallets.get_owned()`. It returns the wallet only if `wallet.user_id` is the caller's id.
- Someone else's wallet gets the same **404** as a wallet that doesn't exist. A 403 would confirm that the id exists.
- The owner check runs in the service layer, so a new route can't skip it by forgetting a decorator.
- Logout only revokes refresh tokens that belong to the caller (`user_id` is part of the `UPDATE`).

**Tests:**
- `test_wallets.py::test_another_users_wallet_looks_like_it_does_not_exist`: Sara gets 404 reading, depositing into or sending from Ali's wallet. **This is part of the Phase 3 "Done when".**
- The ledger invariant test includes transfers from someone else's wallet, and they must be refused.
- `test_sessions.py::test_nobody_can_revoke_someone_elses_token`.

**Open:**
- Wallet ids are sequential, and `POST /transfers` to an unknown recipient answers `recipient_not_found`. So someone can find out which wallet ids exist, though never touch them.
- A later version could send money to a user handle or email instead, or use random public ids.

## API2 · Broken Authentication

**Risk:** weak login, token or session handling lets an attacker act as someone else.

**What the app does:**

*Passwords*
- Hashed with **Argon2** (pwdlib), 12 to 128 characters.
- A wrong password and an unknown email give the **same answer**, after the same hashing time (a dummy hash for unknown emails).

*Brute force, from both sides*
- **Per IP:** 10 login attempts a minute (Redis), counted before any hashing.
- **Per account:** a lockout after 5 wrong passwords **or 2FA codes** (PostgreSQL).
- A locked account answers like a wrong password. A correct password alone doesn't reset the count when 2FA is on.

*Two-factor login (TOTP)*
- Required for 2FA users, for turning 2FA off, for changing the password with 2FA on, and for every admin route.
- Secrets are **encrypted** with Fernet, using a key from the environment.
- A code is accepted **once** (the last used time step is stored). The user row is locked while a code is checked.

*Access tokens*
- JWTs signed with HS256, with the algorithm fixed on decode (no `alg: none`) and a `type` claim. An MFA token or a refresh token can't stand in for an access token.
- Valid for **15 minutes**.
- A `ver` claim must match `users.token_version`. Raising that number ends every access token at once.

*Refresh tokens*
- 256 random bits, stored only as SHA-256 hashes.
- **Rotated on every use** with one atomic `UPDATE`.
- A rotated token that is used again ends **every** session of the user (reuse detection).
- A refreshed session can't outlive the original 7 days.
- Logout revokes one device or all of them. A password change ends every session.

**Tests:**
- `test_brute_force.py`: 5 wrong passwords lock the account (**Phase 3 "Done when"**); wrong 2FA codes lock it too; the per-IP login limit.
- `test_two_factor.py`: the two-step login; a code works only once; 10 parallel uses of one code log in once; codes for large transfers.
- `test_sessions.py`: rotation; reuse ends every session; 10 parallel refreshes rotate once; logout; password change.
- `tests/unit/test_tokens.py`: forged, unsigned, tampered, expired and wrong-type tokens are refused.

**Open:**
- No email verification and no "forgot password" flow yet.
- After a logout on one device, that device's access token works until it expires (15 minutes at most). "Log out everywhere" ends it at once.
- HS256 uses one shared secret. If other services ever verify tokens, switch to RS256 or EdDSA, so they only hold a public key.

## API3 · Broken Object Property Level Authorization

**Risk:** a response leaks fields it shouldn't (a password hash), or a request sets fields it shouldn't (`"role": "admin"`, `"status": "active"`, `"balance": 1000000`). The second case is "mass assignment".

**What the app does:**
- Every response has an explicit Pydantic schema. `UserOut` has `id`, `email` and `two_factor_enabled`: never the password hash, the 2FA secret, the role, the lock state or the token version.
- Request schemas only contain what a client may set. Services take those values one by one, never a whole object. Unknown fields such as `role`, `status` or `balance` are ignored and can't reach the database.
- A balance is never a stored field anyone could set. It is computed from the ledger.

**Tests:**
- `test_auth.py::test_register_returns_the_user_without_the_password`: checks the exact set of fields returned.
- `test_two_factor.py::test_secret_is_encrypted_in_the_database`.
- `test_errors_and_logs.py`: a rejected password is never echoed back in a validation error.

**Open:**
- Unknown fields are ignored, not refused. `extra="forbid"` on request models would surface client bugs sooner.

## API4 · Unrestricted Resource Consumption

**Risk:** requests that are too many, too big or too expensive slow the API down or run up costs.

**What the app does:**
- **Rate limits** in Redis, shared by every API process:
  - Login and the 2FA step: 10 a minute per IP.
  - Registration: 10 a minute per IP.
  - Transfers: 30 a minute per user.
  - Past the limit: 429 with `Retry-After`.
- **Capped work per request:**
  - Passwords are at most 128 characters, which bounds the Argon2 cost.
  - Amounts are at most 1,000,000 MAD per operation.
  - Lists are paginated, 100 items at most.
  - Idempotency keys and other headers have length limits.
- **Bounded database use:** a fixed pool (10 + 20 connections). The 200-parallel test found and fixed a connection-pool freeze.
- **Fast failure:** short Redis timeouts (0.5 s), so a slow Redis can't stall every request.

**Tests:**
- `test_brute_force.py`: the login, registration and transfer limits, and the fail-open behaviour when Redis is down.
- `test_concurrency.py`: 200 transfers at once over HTTP.
- `docs/load-test-results.md`: 500 transfers at once.

**Open:**
- No limit on request body size in the app. A middleware that refuses large bodies early would be a cheap addition.
- The rate limits **fail open** if Redis is down, by design. The PostgreSQL lockout keeps protecting passwords, but transfers then rely on the fraud rules alone.

## API5 · Broken Function Level Authorization

**Risk:** an ordinary user calls an admin function.

**What the app does:**
- Every `/admin` route sits behind **one router-level dependency** (`require_admin`). A new admin route can't be added without the check.
- Non-admins get **403**.
- Admins also need a token from a **2FA login** (`amr` contains `otp`), so a stolen admin password isn't enough.
- The admin role can only be granted from the **command line** (`python -m app.cli make-admin`). No API route sets `role`.
- Every admin action goes into the audit log under the admin's id.

**Tests:** `test_admin.py`.
- Every admin route answers 403 to an ordinary user and 401 without a token.
- An admin without a 2FA login gets 403.
- Admin actions are audited.

## API6 · Unrestricted Access to Sensitive Business Flows

**Risk:** a legitimate flow used at a scale or in a way that hurts the business: draining a wallet, mass account creation, replayed payments.

**What the app does:**
- **Double spending:** wallet row locks, taken lowest id first, with the balance checked under the lock.
- **Double payments:** a required `Idempotency-Key`, saved in the same transaction as the transfer.
- **Large transfers** aren't blocked behind a 2FA code (a product choice, to keep payments simple); a large transfer from a new device raises a fraud alert instead.
- **Transfer bursts:** a per-user rate limit, plus **fraud rules** that raise alerts:
  - more than 5 transfers a minute;
  - more than 5 times the usual amount;
  - a large transfer from a new device.
- An admin can freeze a wallet, and the freeze is enforced under the same row lock as transfers.
- **Mass sign-up:** a per-IP registration limit.

**Tests:**
- `test_fraud.py::test_a_burst_of_transfers_raises_one_alert`: **Phase 3 "Done when"**.
- The other fraud rules, `test_transfers.py`, `test_idempotency.py`, `test_concurrency.py`.
- `test_admin.py::test_admin_reviews_an_alert_and_freezes_the_wallet`.

**Open:**
- No CAPTCHA and no email verification at sign-up, so a botnet with many IPs could still create accounts.
- Fraud alerts flag; they don't block. Auto-freezing on certain rules is a business decision, not a technical one.

## API7 · Server Side Request Forgery (SSRF)

**Risk:** the API fetches a URL that a client supplied, and is tricked into calling internal services.

**What the app does:**
- The API never makes an outgoing HTTP request based on client input. There are no webhooks, URL previews or file imports.
- The QR code for 2FA is generated locally from the server's own `otpauth://` link.

**Open:** if webhooks are added later (for example, "notify my server when I receive money"), they need:
- an allow-list of schemes and ports;
- refusal of private and link-local IP ranges after DNS resolution;
- no redirects;
- a short timeout.

## API8 · Security Misconfiguration

**Risk:** unsafe defaults, verbose errors, missing hardening.

**What the app does:**
- **Secrets only from the environment:** `.env` is git-ignored, and `.env.example` holds placeholders.
  - The JWT secret must be at least 32 characters.
  - The 2FA encryption key must be a valid Fernet key, or the app refuses to start.
  - Passwords and keys are `SecretStr`, hidden in logs.
- **Errors:** one JSON shape with a code and a request ID. A crash answers a plain 500, with the traceback in the server log only.
- **Logs:** query strings are never logged (they can carry tokens), and passwords and codes never reach the audit log.
- **Network (local):** Docker ports are bound to `127.0.0.1`, so nothing is reachable from the local network.
- **Cross-origin access:** no CORS middleware, so browsers block cross-origin calls by default.
- **Database:** the ledger and the audit log are insert-only, enforced by PostgreSQL triggers.
- **Production (Phase 4):**
  - The image runs as a non-root user that can't change the code, without `--reload` or dev tools.
  - Every response carries `nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, `Cache-Control: no-store` and a CSP that allows nothing (except on the Swagger page, which loads its scripts from a CDN). Production adds HSTS.
  - Behind the host's proxy, the client IP is read from the right end of `X-Forwarded-For`, so a forged header can't pick the IP the rate limits count.
  - CI runs Ruff, mypy, Bandit, pip-audit and every test on each push, with actions pinned to commit SHAs and a read-only token.

**Tests:**
- `tests/unit/test_config.py`.
- `tests/unit/test_security_headers.py` and `tests/unit/test_client_ip.py`.
- `test_errors_and_logs.py`: a crash leaks no internals.
- `test_audit_log.py`: the database refuses UPDATE, DELETE and TRUNCATE.

**Open:**
- Swagger (`/docs`) stays public on purpose: this is a demo API for recruiters, and the page only describes what the API already exposes. A real service would hide it or put it behind a login.
- The app connects to Neon as the database owner. A separate role with only the grants it needs would be a second line behind the triggers.

## API9 · Improper Inventory Management

**Risk:** forgotten old versions, debug endpoints or undocumented hosts stay exposed.

**What the app does:**
- One service and one version. The OpenAPI document is generated from the code, so it always matches what is deployed.
- No debug routes.
- Admin routes are listed and protected.
- Every route is covered by tests, and `PLAN.md` and this review list what exists.

**Open:**
- No version prefix (`/v1`) yet. Add one before the first breaking change, and retire old versions on a schedule.

## API10 · Unsafe Consumption of APIs

**Risk:** trusting data from third-party APIs more than user input.

**What the app does:**
- No third-party APIs are called. Deposits are simulated from the system wallet.
- Third-party code is still a supply chain: `uv.lock` pins every dependency with hashes.

**Open:**
- `pip-audit` and Bandit run in CI on every push; a new vulnerability in a locked dependency turns the pipeline red.
- A real bank or card provider would need its own handling:
  - validate its webhook signatures;
  - treat its data as untrusted input;
  - set timeouts;
  - make its callbacks idempotent.
