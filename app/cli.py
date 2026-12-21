"""Admin tasks that must not be reachable over HTTP.

    docker compose exec api python -m app.cli make-admin someone@example.com
    docker compose exec api python -m app.cli seed-demo
    python -m app.cli run-scheduled --every 60   (the worker service in docker-compose.yml)

Making an admin through the API would need an admin to exist first, and would put the
most powerful action in the app behind a single endpoint that attackers could aim at.
Needing a shell on the server is a much higher bar.
"""

import argparse
import logging
import sys
import time
from collections.abc import Sequence

from app.db import get_sessionmaker
from app.logs import setup_logging
from app.services import admin, demo, schedules


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    commands = parser.add_subparsers(dest="command", required=True)
    make_admin = commands.add_parser("make-admin", help="give a registered user the admin role")
    make_admin.add_argument("email")
    make_support = commands.add_parser(
        "make-support", help="give a registered user the support role (messages only)"
    )
    make_support.add_argument("email")
    commands.add_parser(
        "seed-demo", help="create five demo users with three months of history (not in production)"
    )
    run = commands.add_parser("run-scheduled", help="pay the scheduled transfers that are due")
    run.add_argument(
        "--every", type=int, metavar="SECONDS", help="keep running, one pass every SECONDS"
    )
    args = parser.parse_args(argv)

    if args.command == "seed-demo":
        return _seed_demo()
    if args.command == "run-scheduled":
        return _run_scheduled(args.every)

    grant = admin.make_support if args.command == "make-support" else admin.make_admin
    with get_sessionmaker()() as session:
        try:
            user = grant(session, args.email)
        except admin.UserNotFoundError:
            print(f"No user with email {args.email}", file=sys.stderr)
            return 1
    print(f"{user.email} is now {user.role}. They must log in with 2FA to use /admin routes.")
    return 0


def _seed_demo() -> int:
    with get_sessionmaker()() as session:
        try:
            accounts, created = demo.seed(session)
        except demo.SeedingRefusedError:
            print(
                "Refused: demo users have a public password, so not in production.", file=sys.stderr
            )
            return 1
    print("Demo users created:" if created else "Demo users already exist, nothing changed:")
    for account in accounts:
        print(
            f"  {account.email:<24} {account.account_type:<8} wallet {account.wallet_id:<4}"
            f" {_mad(account.balance):>14}"
        )
    print(f"Password for all of them: {demo.DEMO_PASSWORD}")
    print("Swagger: http://localhost:8000/docs > Authorize > log in with one of them.")
    return 0


def _run_scheduled(every: int | None) -> int:
    setup_logging()
    log = logging.getLogger("app.worker")
    while True:
        with get_sessionmaker()() as session:
            summary = schedules.run_due(session)
        if summary.paid or summary.failed:
            log.info("scheduled transfers", extra={"paid": summary.paid, "failed": summary.failed})
        if every is None:
            print(f"Scheduled transfers: {summary.paid} paid, {summary.failed} failed.")
            return 0
        time.sleep(every)


def _mad(centimes: int) -> str:
    return f"{centimes // 100:,}.{centimes % 100:02d} MAD"


if __name__ == "__main__":
    sys.exit(main())
