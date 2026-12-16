"""Admin tasks that must not be reachable over HTTP.

    docker compose exec api python -m app.cli make-admin someone@example.com

Making an admin through the API would need an admin to exist first, and would put the
most powerful action in the app behind a single endpoint that attackers could aim at.
Needing a shell on the server is a much higher bar.
"""

import argparse
import sys
from collections.abc import Sequence

from app.db import get_sessionmaker
from app.services import admin


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    commands = parser.add_subparsers(dest="command", required=True)
    make_admin = commands.add_parser("make-admin", help="give a registered user the admin role")
    make_admin.add_argument("email")
    args = parser.parse_args(argv)

    with get_sessionmaker()() as session:
        try:
            user = admin.make_admin(session, args.email)
        except admin.UserNotFoundError:
            print(f"No user with email {args.email}", file=sys.stderr)
            return 1
    print(f"{user.email} is now an admin. They must log in with 2FA to use /admin routes.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
