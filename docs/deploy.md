# Deploying SecureWallet

The live API runs on **Render** (free web service, built from `Dockerfile`), with a free
**Neon** PostgreSQL and a free Render Key Value (Redis) for the rate limits. Everything
except the secrets is described in [`render.yaml`](../render.yaml).

| Piece | Where | Free-plan limits |
| --- | --- | --- |
| API | Render web service, Frankfurt | Sleeps after 15 minutes without requests; the next request waits about a minute |
| PostgreSQL 17 | Neon, AWS Frankfurt | A small storage quota (see Neon's pricing page); the database pauses when idle and wakes again on the next query |
| Redis | Render Key Value, Frankfurt | In memory only: a restart resets the one-minute rate-limit windows |

Why not Render's own PostgreSQL: its free database is deleted after 30 days.

## First deploy

1. **Neon:** create a project (PostgreSQL 17, region *AWS Europe Central 1 / Frankfurt*).
   On *Connect*, turn **Connection pooling off** and copy the connection string
   (`postgresql://…neon.tech/neondb?sslmode=require…`). The app keeps its own small pool,
   and Alembic's migrations need a direct connection.
2. **2FA encryption key:** generate a new one (don't reuse the one in your local `.env`):

   ```powershell
   uv run python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
   ```

3. **Render, without a card.** Render asks for a card to create a *Blueprint*, but not
   for single free services, so create the two services by hand. `render.yaml` stays in
   the repo as the written record of the same settings.
   1. *New > Key Value*: name `securewallet-limits`, region *Frankfurt*, instance type
      *Free*. When it is ready, copy its **Internal Key Value URL** (`redis://red-…:6379`).
   2. *New > Web Service*: connect GitHub and pick the `securewallet` repository, branch
      `main`, language *Docker*, region *Frankfurt*, instance type *Free*. Under
      *Advanced*, set the health check path to `/health`.
   3. Add these environment variables before clicking *Deploy*:

      | Key | Value |
      | --- | --- |
      | `APP_ENV` | `production` |
      | `DATABASE_URL` | Neon connection string (step 1) |
      | `TOTP_ENCRYPTION_KEY` | the key from step 2 |
      | `JWT_SECRET` | a new random value: `uv run python -c "import secrets; print(secrets.token_urlsafe(48))"` |
      | `REDIS_URL` | the Internal Key Value URL |
      | `TRUSTED_PROXY_HOPS` | `1` |
      | `WEB_CONCURRENCY` | `1` |
      | `DB_POOL_SIZE` | `5` |
      | `DB_MAX_OVERFLOW` | `5` |

   With a card on the account, *New > Blueprint* creates the same thing from `render.yaml`
   in one step (it then asks only for `DATABASE_URL` and `TOTP_ENCRYPTION_KEY`).

The first build takes a few minutes. On every start the container runs
`alembic upgrade head`, then Uvicorn. Every push to `main` deploys again.

## Settings that matter in production

| Variable | Value on Render | Why |
| --- | --- | --- |
| `APP_ENV` | `production` | Turns on the HSTS header |
| `TRUSTED_PROXY_HOPS` | `1` | Render's proxy appends the caller's IP to `X-Forwarded-For`; the app trusts that one entry only (see `app/security/client_ip.py`) |
| `WEB_CONCURRENCY` | `1` | One Uvicorn process fits in 512 MB |
| `DB_POOL_SIZE`, `DB_MAX_OVERFLOW` | `5`, `5` | At most 10 connections to Neon |

## Making an admin

Render's free plan has no shell, so run the command from your machine against the live
database, with Neon's connection string in the environment for that one command:

```powershell
$env:DATABASE_URL = "<Neon connection string>"; uv run python -m app.cli make-admin you@example.com; Remove-Item Env:DATABASE_URL
```

The admin must turn on 2FA and log in with a code before any `/admin` route answers.

## Rotating a secret

- `JWT_SECRET`: change it in Render and redeploy. Every token stops working; users log in again.
- `TOTP_ENCRYPTION_KEY`: **don't** just replace it: the stored 2FA secrets were encrypted
  with the old key and could no longer be read. Rotating it needs a migration that
  decrypts with the old key and encrypts with the new one (Fernet's `MultiFernet`).
- Neon password: reset it in Neon, then update `DATABASE_URL` in Render.
