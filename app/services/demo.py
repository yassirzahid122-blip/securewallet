"""Demo data, so someone trying the project can log in and see money move at once.

Everything goes through the normal services (register, create, deposit, transfer), so
the demo data has real ledger entries and audit rows, exactly like data made through
the API. Nothing here writes to a table directly.
"""

from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.config import get_settings
from app.repositories import users
from app.services import auth, transfers, wallets

# Public on purpose: it's printed and written in the README. That's why seeding is
# refused in production (see seed below).
DEMO_PASSWORD = "demo-password-123"  # noqa: S105  # nosec B105
ALI = "demo-ali@example.com"
SARA = "demo-sara@example.com"

# Deposits and transfers, in centimes.
DEPOSITS = {ALI: 500_000, SARA: 100_000}
TRANSFERS = [(ALI, SARA, 12_000), (SARA, ALI, 4_550), (ALI, SARA, 30_000)]


class SeedingRefusedError(Exception):
    """Demo users have a published password, so they must never exist in production."""


@dataclass(frozen=True)
class DemoAccount:
    email: str
    wallet_id: int
    balance: int


def seed(session: Session) -> tuple[list[DemoAccount], bool]:
    """Create the demo users once. Returns their accounts and whether anything was created.

    Running it again changes nothing: if a demo user already exists, it only reports the
    current balances. That keeps it safe to run on every `docker compose up`.
    """
    if get_settings().app_env == "production":
        raise SeedingRefusedError

    created = False
    if all(users.get_by_email(session, email) is None for email in (ALI, SARA)):
        wallet_ids = {}
        for email in (ALI, SARA):
            user = auth.register(session, email, DEMO_PASSWORD)
            wallet_ids[email] = wallets.create(session, user.id, "MAD").wallet.id
            wallets.deposit(session, user.id, wallet_ids[email], DEPOSITS[email])
        for sender, recipient, amount in TRANSFERS:
            sender_id = _user_id(session, sender)
            transfers.transfer(
                session, sender_id, wallet_ids[sender], wallet_ids[recipient], amount
            )
        created = True

    accounts = []
    for email in (ALI, SARA):
        user_id = _user_id(session, email)
        views = wallets.list_for_user(session, user_id)
        accounts += [DemoAccount(email, view.wallet.id, view.balance) for view in views]
    return accounts, created


def _user_id(session: Session, email: str) -> int:
    user = users.get_by_email(session, email)
    if user is None:
        raise LookupError(f"demo user {email} is missing")
    return user.id
