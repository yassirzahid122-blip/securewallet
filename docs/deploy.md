# Deploying SecureWallet

> **Status: not deployed.** The project runs locally with `docker compose up`. This
> guide and `deploy/huggingface/setup_space.py` are ready if a live URL is wanted later;
> until the GitHub variable `HF_SPACE` is set, the CI `deploy` job is skipped.

The API can run on **Hugging Face Spaces** (free Docker hosting, built from
`Dockerfile`), with a free **Neon** PostgreSQL and a free **Upstash** Redis for the rate
limits. None of the three asks for a card.

| Piece | Where | Free-plan limits |
| --- | --- | --- |
| API | Hugging Face Space, *CPU basic* | Sleeps after about 48 hours without visits; the next visit rebuilds and wakes it |
| PostgreSQL 17 | Neon | A small storage quota (see Neon's pricing page); the database pauses when idle and wakes on the next query |
| Redis | Upstash | A daily command quota (see Upstash's pricing page); used only for rate-limit counters |

How a change goes live: push to `main` → GitHub Actions runs the checks and the tests →
only if both pass, the `deploy` job uploads the image's files to the Space → the Space
rebuilds the image and restarts → on start the container runs `alembic upgrade head`,
then Uvicorn.

## Things to know before the first deploy

- **A public Space shows its files.** The deploy job uploads only what the image is
  built from (`app/`, `migrations/`, `Dockerfile`, `pyproject.toml`, `uv.lock`), but
  anyone can read them. There are no secrets in them: those live in the Space settings.
- Put Neon and Upstash in the region closest to where the Space runs: every request
  makes several database round trips, so distance multiplies.

## First deploy

### The quick way: the setup script

You need accounts on Hugging Face, Neon and Upstash, a Neon project, an Upstash
Redis database, and the GitHub CLI signed in (`gh auth login`). Then, in this folder:

```powershell
uv run --with huggingface_hub==2.7.0 python deploy/huggingface/setup_space.py
```

It asks for a Hugging Face write token, the Neon connection string (pooling off) and
the Upstash `rediss://` URL. They are hidden as you paste them and never saved or
printed. It makes the two keys itself, creates the Space, fills in the table below,
sets the GitHub variable `HF_SPACE`, then asks you for a fine-grained token for the
GitHub secret `HF_TOKEN`. Delete the write token afterwards.

### By hand

1. **Neon:** create a project with PostgreSQL 17. On *Connect*, turn **Connection
   pooling off** and copy the connection string. The app keeps its own small pool, and
   Alembic's migrations need a direct connection.
2. **Upstash:** create a Redis database (free plan) and copy its `rediss://` URL (with
   two s: TLS).
3. **Two keys**, made on your machine in this folder:

   ```powershell
   uv run python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
   ```

   ```powershell
   uv run python -c "import secrets; print(secrets.token_urlsafe(48))"
   ```

   The first is `TOTP_ENCRYPTION_KEY`, the second `JWT_SECRET`. Make new ones: don't
   reuse the values in your local `.env`.
4. **Hugging Face:** create a Space named `securewallet`: SDK *Docker*, template
   *Blank*, hardware *CPU basic (free)*, visibility *Public*. In the Space's *Settings*:

   | Kind | Name | Value |
   | --- | --- | --- |
   | Secret | `DATABASE_URL` | Neon connection string |
   | Secret | `REDIS_URL` | Upstash `rediss://` URL |
   | Secret | `TOTP_ENCRYPTION_KEY` | first key from step 3 |
   | Secret | `JWT_SECRET` | second key from step 3 |
   | Variable | `APP_ENV` | `production` |
   | Variable | `TRUSTED_PROXY_HOPS` | `1` (checked after the first deploy, see below) |
   | Variable | `DOCS_FRAME_ANCESTORS` | `https://huggingface.co` |
   | Variable | `WEB_CONCURRENCY` | `1` |
   | Variable | `DB_POOL_SIZE` | `5` |
   | Variable | `DB_MAX_OVERFLOW` | `5` |

5. **A Hugging Face token for GitHub:** in Hugging Face, *Settings > Access Tokens >
   Create new token*, type *Fine-grained*, with write access to this one Space only.
6. **GitHub:** in the repository, *Settings > Secrets and variables > Actions*:
   - secret `HF_TOKEN`: the token from step 5;
   - variable `HF_SPACE`: `spaces/<your Hugging Face username>/securewallet`.

The next push to `main` deploys. The API is then at
`https://<username>-securewallet.hf.space` (Swagger at `/docs`; `/` redirects there).

## Settings that matter in production

| Variable | Why |
| --- | --- |
| `APP_ENV=production` | Turns on the HSTS header |
| `TRUSTED_PROXY_HOPS` | How many entries at the right end of `X-Forwarded-For` were written by the host's proxies. The app reads the client IP there, so a client can't forge it (see `app/security/client_ip.py`). Checked on the live site by sending a fake `X-Forwarded-For` and reading the audit log |
| `DOCS_FRAME_ANCESTORS` | The Space page shows the app in a frame; only the Swagger page may be framed, and only by huggingface.co |
| `WEB_CONCURRENCY=1` | One Uvicorn process |
| `DB_POOL_SIZE`, `DB_MAX_OVERFLOW` | At most 10 connections to Neon |

## Making an admin

The Space has no shell, so run the command from your machine against the live database,
with Neon's connection string in the environment for that one command:

```powershell
$env:DATABASE_URL = "<Neon connection string>"; uv run python -m app.cli make-admin you@example.com; Remove-Item Env:DATABASE_URL
```

The admin must turn on 2FA and log in with a code before any `/admin` route answers.

## Rotating a secret

- `JWT_SECRET`: change it in the Space settings (the Space restarts). Every token stops
  working; users log in again.
- `TOTP_ENCRYPTION_KEY`: **don't** just replace it: the stored 2FA secrets were encrypted
  with the old key and could no longer be read. Rotating it needs a migration that
  decrypts with the old key and encrypts with the new one (Fernet's `MultiFernet`).
- `HF_TOKEN`: create a new token, update the GitHub secret, delete the old token.
- Neon or Upstash password: reset it there, then update the Space secret.
