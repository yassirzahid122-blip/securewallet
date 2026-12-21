# SecureWallet: instructions for Claude Code

SecureWallet is a secure wallet and payments API in Python, built by Yassir Zahid as a CV project.
The full plan, with phases, task lists and the data model, is in `PLAN.md`. Read it before starting any work.

## How we work

- **Work one phase at a time, in the order in PLAN.md.** Don't start the next phase until the current one's "Done when" check passes.
- **Before writing code for a task, say in a few lines what you're going to do,** then do it.
- **When a task is done, tick its box in PLAN.md** (`- [ ]` becomes `- [x]`).
- **This is a learning project.** Yassir must be able to explain every part in an interview. When you introduce something non-obvious (row locking, idempotency, TOTP, token rotation), add a short comment explaining *why*, and summarise it in plain words at the end of your reply.
- **Write tests together with the code, not afterwards.** Each phase ends with tests passing.
- **Make small, focused git commits** with clear messages, one per task where possible.
- **After each phase, show Yassir the work before starting the next one.** Add that phase's section to the progress report (`docs/progress/index.html`, published as the "SecureWallet progress" artifact, slug `6522fed9-5c45-4850-a2d1-13c29ab70a9b`): what was built, the checks that passed with real numbers, the commits, how to try it, and the interview notes. Then republish it, share the link, and wait for a go-ahead.

## Rules that must never be broken

- Money is stored as **integer centimes** (MAD). Never use floats for amounts.
- Balances come from the **ledger**. Every transfer writes exactly two ledger entries that sum to 0, and ledger rows are never updated or deleted.
- Lock wallets in a **fixed order** (lowest id first) inside one database transaction.
- Passwords are hashed with **pwdlib + Argon2**. Tokens use **PyJWT**.
- **No secrets in the repo.** Settings come from environment variables. Commit `.env.example`, never `.env`.
- The audit log is **insert-only**.
- Every endpoint checks that the user **owns** the wallet or resource they're touching.

## Stack

Python 3.12+, uv, FastAPI, Pydantic, PostgreSQL, SQLAlchemy 2.0, Alembic, Redis, pytest, Testcontainers, httpx, k6, Ruff, mypy, Bandit, pip-audit, Docker Compose, GitHub Actions.

## Commands

- First time: copy `.env.example` to `.env` and set a password (on this machine `POSTGRES_PORT=5433`, because a local PostgreSQL already uses 5432)
- Start everything: `docker compose up` (API on http://localhost:8000, Swagger at `/docs`)
- Production image: `docker build -t securewallet .` (deploy steps in `docs/deploy.md`: Hugging Face Spaces, Neon, Upstash)
- Start only the database and Redis: `docker compose up -d db redis`
- Run the tests: `uv run pytest`
- Web app: `npm --prefix frontend run dev` (http://localhost:5173, API must be running); tests `npm --prefix frontend test`
- End-to-end tests (Playwright): `npm --prefix frontend run e2e`, against an API on its own database (steps in `frontend/e2e/README.md`)
- Monitoring: Grafana at http://localhost:3000 and Prometheus at http://localhost:9090 come up with `docker compose up`
- Lint, format check and type-check: `uv run ruff check . && uv run ruff format --check . && uv run mypy app`
- New migration: `uv run alembic revision --autogenerate -m "message"`, then `uv run alembic upgrade head`
