# Load test results

Phase 2 load test: 500 transfers sent at the same moment, then a check that no money was
lost or created. Script: [`tests/load/transfers.js`](../tests/load/transfers.js).

## Result

**0 balance errors in every run.** After each run, the 50 test wallets held exactly the
5,000,000 centimes (50,000.00 MAD) deposited into them, no balance was negative, and
every retried request was replayed instead of paying twice.

| Run (Dec 16, 2026) | API | Transfer requests | Load phase | Transfers/s | p95 latency | Succeeded | Refused (no funds) | Retries replayed | Balance errors |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Dev server | 1 process, auto-reload | 579 | 8.89 s | 65 | 8.19 s | 453 | 47 | 79 | **0** |
| Load config, run 1 | 4 workers | 589 | 7.34 s | 80 | 6.57 s | 448 | 52 | 89 | **0** |
| Load config, run 2 | 4 workers | 576 | 5.10 s | 113 | 4.61 s | 436 | 64 | 76 | **0** |
| Load config, run 3 | 4 workers | 585 | 5.00 s | 117 | 4.51 s | 432 | 68 | 85 | **0** |

- **Transfer requests** = 500 transfers plus the retries. Transfers/s = transfer requests ÷ load phase.
- **Load phase** is timed by the script from the end of setup to the start of teardown. k6's
  own "/s" figures average over the whole run, including the slow Argon2 sign-ups in setup,
  so they understate the load.
- **Refused** transfers are expected: amounts are random up to 500.00 MAD, so some senders
  run out of money. They answer `409 Insufficient funds` and write nothing.
- No request failed with an unexpected status (5xx, 401, 422…) in any run.

## Phase 3 rerun: with the security layers on

Phase 3 adds work to every transfer. A rate-limit check goes to Redis, an audit row is written in the transfer's transaction, and three fraud rules run after the commit. The same test was run again on Dec 16, 2026, with the 4-worker load config (which also lifts the per-IP and per-user rate limits, see below).

| Run | Transfer requests | Load phase | Transfers/s | p95 latency | Balance errors |
| --- | ---: | ---: | ---: | ---: | ---: |
| Right after rebuilding the image, run 1 | 595 | 13.80 s | 43 | 12.88 s | **0** |
| Right after rebuilding the image, run 2 | 595 | 12.44 s | 48 | 11.75 s | **0** |
| Right after rebuilding the image, run 3 | 576 | 14.43 s | 40 | 13.60 s | **0** |
| Fraud rules switched off (experiment), run 1 | 577 | 6.70 s | 86 | 6.06 s | **0** |
| Fraud rules switched off (experiment), run 2 | 583 | 6.47 s | 90 | 5.85 s | **0** |
| Everything on, after a restart | 595 | 7.03 s | 85 | 6.46 s | **0** |
| Everything on, run 2 | 571 | 7.25 s | 79 | 6.54 s | **0** |
| Everything on, run 3 | 581 | 7.57 s | 77 | 6.76 s | **0** |

**What this shows:**
- **The ledger held in every run:** the 50 wallets kept exactly 5,000,000 centimes, no balance went negative, every retry was replayed, and nothing returned an unexpected status.
- **The fraud rules cost little:** switching them off saved about half a second per run of 500 transfers, within the run-to-run noise. Their queries use `ix_transfers_from_wallet_id` and take about 0.4 ms each.
- **The first three runs after the rebuild were twice as slow**, and their p95 broke the test's 10 s threshold. The same code, restarted, then ran 77 to 85 transfers per second, close to Phase 2's 80 to 117. I could not prove the cause: PostgreSQL only keeps the time of its latest autovacuum, so stale table statistics on the grown tables can't be confirmed or ruled out. If it shows up again, the next step is to run `ANALYZE` before the test and compare.
- **Where the time goes:** sampling `pg_stat_activity` during a run found the same pattern as in Phase 2. 63% of waits are on wallet row locks, and 34% are the app's next query.

**Rate limits in this test:** k6 signs up and logs in 50 users from one IP and sends bursts, so `docker-compose.load.yml` lifts the login, registration and transfer limits. With the normal limits, setup would stop at the 11th sign-up with a 429, which is the limits doing their job. The fraud rules stay on and flag the bursts: the first three runs alone raised 191 velocity alerts.

## What was tested

| Step | What happens |
| --- | --- |
| Setup | 50 users register, log in, open a MAD wallet, deposit 1,000.00 MAD each |
| Load | 500 virtual users each send one transfer at once: random sender, recipient and amount (0.01–500.00 MAD) |
| Retries | One in five successful transfers is sent again with the same `Idempotency-Key`; it must come back as a replay of the same transfer |
| Teardown | Read all 50 balances: they must sum to 5,000,000 centimes, none negative. Thresholds fail the run on any balance error or unexpected status |

## Where the time goes

Four worker processes were only about 1.2–1.8× faster than one, so Python is not the main
limit. During a run I sampled PostgreSQL's `pg_stat_activity` every half second:

| What database sessions were waiting on | Share of samples |
| --- | ---: |
| Row locks (`Lock:tuple`, `Lock:transactionid`): transfers queuing for the same wallet | 65% |
| The app sending its next query (`Client:ClientRead`) | 31% |
| Running on CPU | 3% |
| Disk flush at commit (`IO:WalSync`) | 1% |

The limit is **lock contention on hot wallets**, and it is by design: two transfers that
touch the same wallet must take turns, or they could both spend the same money. This test
is deliberately harsh, with 500 transfers over only 50 wallets, so about 20 transfers
queue on each wallet. Real traffic is spread over many more wallets, so far fewer
transfers queue for the same lock. Disk flushes were not a factor.

## Setup and caveats

- **Machine:** laptop with an Intel Core i3-10110U (2 cores, 4 threads), 8 GB RAM, Windows 11,
  Docker Desktop 29.10 with 4 CPUs and 4 GB for containers. k6, the API and PostgreSQL all
  share those 4 CPUs, so k6 itself takes CPU from the API.
- **Versions:** k6 2.4.0 (`grafana/k6:2.4.0`), PostgreSQL 17, Python 3.12, Uvicorn.
- **Dev server** = the normal `docker compose up` API (one process, auto-reload on).
  **Load config** = [`docker-compose.load.yml`](../docker-compose.load.yml): 4 Uvicorn
  workers, no reload, each with a pool of 10 + 10 connections (80 at most, under
  PostgreSQL's default 100).
- Run-to-run spread is large (5.0–7.3 s with the same settings) on a shared laptop.
  These numbers are a floor, not a benchmark of the design.

## How to run it

```powershell
docker compose -f docker-compose.yml -f docker-compose.load.yml up -d --wait
docker run --rm --network securewallet_default -v "${PWD}/tests/load:/scripts" -e BASE_URL=http://api:8000 grafana/k6:2.4.0 run /scripts/transfers.js
docker compose up -d
```

The last command switches the API back to the dev server.
