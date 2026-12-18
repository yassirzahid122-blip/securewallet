"""A two-minute tour of SecureWallet against a running API.

Start the stack with `docker compose up -d`, then run:

    uv run python scripts/demo.py

It creates two fresh users (Ali and Sara) and shows, step by step, the
behaviour the project is built around. Every line it prints comes from a real
HTTP response.
"""

from __future__ import annotations

import os
import sys
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

import httpx
import pyotp

API = os.environ.get("SECUREWALLET_URL", "http://localhost:8000")
PASSWORD = "a-long-demo-password-123"  # noqa: S105 - throwaway demo users
http = httpx.Client(base_url=API, timeout=30)


def mad(centimes: int) -> str:
    # Amounts travel as integer centimes; only the display divides by 100.
    return f"{centimes // 100:,}.{centimes % 100:02d} MAD"


def result(response: httpx.Response) -> str:
    body = response.json() if response.content else {}
    if isinstance(body, dict) and "error" in body:
        return f"{response.status_code} {body['error']['code']}"
    return str(response.status_code)


def line(label: str, outcome: str) -> None:
    print(f"   {label:<60} {outcome}")


def key() -> dict[str, str]:
    return {"Idempotency-Key": uuid.uuid4().hex}


def balance(wallet_id: int, auth: dict[str, str]) -> int:
    return int(http.get(f"/wallets/{wallet_id}", headers=auth).json()["balance"])


def login(email: str, password: str = PASSWORD) -> httpx.Response:
    return http.post("/auth/login", data={"username": email, "password": password})


def bearer(tokens: dict[str, str]) -> dict[str, str]:
    return {"Authorization": f"Bearer {tokens['access_token']}"}


def transfer(src: int, dst: int, amount: int, auth: dict[str, str], **extra: str) -> httpx.Response:
    body = {"from_wallet_id": src, "to_wallet_id": dst, "amount": amount}
    return http.post("/transfers", json=body, headers={**auth, **key(), **extra})


def main() -> None:
    try:
        http.get("/health").raise_for_status()
    except httpx.HTTPError:
        sys.exit(f"No API at {API}. Start it with: docker compose up -d")

    tag = uuid.uuid4().hex[:6]
    ali_email, sara_email = f"ali-{tag}@example.com", f"sara-{tag}@example.com"
    for email in (ali_email, sara_email):
        http.post("/auth/register", json={"email": email, "password": PASSWORD}).raise_for_status()
    ali, sara = bearer(login(ali_email).json()), bearer(login(sara_email).json())
    ali_wallet = http.post("/wallets", json={"currency": "MAD"}, headers=ali).json()["id"]
    sara_wallet = http.post("/wallets", json={"currency": "MAD"}, headers=sara).json()["id"]
    http.post(
        f"/wallets/{ali_wallet}/deposits", json={"amount": 1_000_000}, headers={**ali, **key()}
    ).raise_for_status()
    print(f"Ali ({ali_email}) has wallet {ali_wallet} with {mad(1_000_000)}.")
    print(f"Sara ({sara_email}) has wallet {sara_wallet}, empty.\n")

    print("1. A transfer, and the same request sent twice")
    retry = {"Idempotency-Key": uuid.uuid4().hex}
    body = {"from_wallet_id": ali_wallet, "to_wallet_id": sara_wallet, "amount": 25_000}
    first = http.post("/transfers", json=body, headers={**ali, **retry})
    again = http.post("/transfers", json=body, headers={**ali, **retry})
    line(f"Ali sends {mad(25_000)}", f"{first.status_code}, transfer {first.json()['id']}")
    line(
        "the client retries with the same Idempotency-Key",
        f"{again.status_code}, transfer {again.json()['id']}",
    )
    line("Sara's balance (charged once, not twice)", mad(balance(sara_wallet, sara)))

    print("2. Money that isn't there, and wallets that aren't yours")
    line(
        f"Sara (250.00 MAD) sends {mad(100_000)}",
        result(transfer(sara_wallet, ali_wallet, 100_000, sara)),
    )
    line("Sara reads Ali's wallet", result(http.get(f"/wallets/{ali_wallet}", headers=sara)))
    line("Sara sends from Ali's wallet", result(transfer(ali_wallet, sara_wallet, 100, sara)))

    print("3. Ten transfers at the same moment, in both directions")
    before = balance(ali_wallet, ali) + balance(sara_wallet, sara)
    jobs = [(ali_wallet, sara_wallet, 1_000, ali)] * 5 + [(sara_wallet, ali_wallet, 500, sara)] * 5
    with ThreadPoolExecutor(max_workers=10) as pool:
        codes = sorted(r.status_code for r in pool.map(lambda j: transfer(*j), jobs))
    after = balance(ali_wallet, ali) + balance(sara_wallet, sara)
    line("status codes", str(codes))
    line("money in both wallets, before and after", f"{mad(before)} -> {mad(after)}")

    print("4. Large transfers (5,000.00 MAD or more) need a 2FA code")
    line(
        f"Ali sends {mad(600_000)}, no 2FA set up",
        result(transfer(ali_wallet, sara_wallet, 600_000, ali)),
    )
    totp = pyotp.TOTP(http.post("/auth/2fa/setup", headers=ali).json()["secret"])
    line(
        "Ali turns on 2FA with a code from his app",
        result(http.post("/auth/2fa/enable", json={"code": totp.now()}, headers=ali)),
    )
    line(
        f"Ali sends {mad(600_000)} without a code",
        result(transfer(ali_wallet, sara_wallet, 600_000, ali)),
    )
    wait = 31 - time.time() % 30
    print(f"   (that code is now used up, so waiting {wait:.0f} s for the next one)")
    time.sleep(wait)
    code = {"X-TOTP-Code": totp.now()}
    line(
        f"Ali sends {mad(600_000)} with a fresh code",
        result(transfer(ali_wallet, sara_wallet, 600_000, ali, **code)),
    )
    line(
        "a copied request reuses that code",
        result(transfer(ali_wallet, sara_wallet, 600_000, ali, **code)),
    )

    print("5. Someone guesses Sara's password")
    guesses = [login(sara_email, f"wrong-guess-{i}").status_code for i in range(5)]
    line("5 wrong passwords", str(guesses))
    line("then the right password (locked: same answer as a wrong one)", result(login(sara_email)))

    print("\nFinal balances (computed from the ledger):")
    line("Ali", mad(balance(ali_wallet, ali)))
    line("Sara", mad(balance(sara_wallet, sara)))
    line("total, same as the deposit", mad(balance(ali_wallet, ali) + balance(sara_wallet, sara)))


if __name__ == "__main__":
    main()
