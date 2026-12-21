# End-to-end tests

One Playwright test, in a real Chromium, tells the whole story: Ali logs in and a reload
keeps him logged in, he sends Sara money and deposits a check, an admin logs in with a
2FA code and approves it, and Ali's open page shows the approval within 2 seconds.

CI runs it on every push (the `e2e` job). To run it on your machine, use a database of
its own, since the test creates an admin with 2FA:

```powershell
docker compose up -d db redis
docker compose exec db sh -c 'createdb -U "$POSTGRES_USER" sw_e2e'
$env:POSTGRES_DB = "sw_e2e"; $env:REDIS_URL = "redis://localhost:6379/2"
uv run alembic upgrade head
uv run uvicorn app.main:app --port 8002
```

Then, in a second terminal with the same two variables set:

```powershell
$env:API_URL = "http://localhost:8002"
npx --prefix frontend playwright install chromium
npm --prefix frontend run e2e
```

The setup seeds the demo customers and makes `e2e-admin@example.com` an admin through
the command line, as an operator would. Its 2FA secret is kept in
`e2e/.admin-totp-secret` (git-ignored), so the test can be run again on the same database.

## The README's screenshots

`screenshots.spec.ts` walks through every screen and saves the pictures to
`docs/images/screens`, plus the frames of the demo GIF. Use a fresh database, so the
pictures show the demo data only and not what earlier test runs left:

```powershell
docker compose exec db sh -c 'createdb -U "$POSTGRES_USER" sw_screens'
$env:POSTGRES_DB = "sw_screens"; $env:REDIS_URL = "redis://localhost:6379/3"
uv run alembic upgrade head
uv run uvicorn app.main:app --port 8003
```

Then, in a second terminal with the same two variables set:

```powershell
$env:API_URL = "http://localhost:8003"
npm --prefix frontend run screenshots
uv run python scripts/make_demo_gif.py
```

Its admin's 2FA secret goes to `e2e/.admin-totp-secret-screens`, so it never mixes with
the end-to-end database's.
