---
title: SecureWallet
emoji: 💳
colorFrom: blue
colorTo: gray
sdk: docker
app_port: 8000
pinned: false
short_description: Secure wallet and payments API with a double-entry ledger
---

# SecureWallet

A wallet and payments API in Python (FastAPI, PostgreSQL, Redis): double-entry ledger,
safe concurrent transfers, idempotency keys, two-factor login, rate limits, an
insert-only audit log and fraud alerts.

Open the interactive docs at `/docs` to register, log in and send money between wallets.

This Space is deployed automatically from the project's GitHub repository after every
green CI run. Amounts are fake: no real money moves.
