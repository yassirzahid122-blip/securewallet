"""Demo data, so someone trying the project can log in and see money move at once.

Everything goes through the normal services (register, create, deposit, transfer), so
the demo data has real ledger entries and audit rows, exactly like data made through
the API. Nothing here writes to a table directly.

Five people with names get three months of history: monthly salaries, rent, bills and
the small payments friends send each other. The only thing the API couldn't do is the
dates: the seed passes `at` to put each payment in the past (see ledger.record_movement).
A fixed random seed makes the history the same on every machine.
"""

import io
import random
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from PIL import Image, ImageDraw, ImageFont
from sqlalchemy.orm import Session

from app.config import get_settings
from app.repositories import users
from app.services import auth, checks, transfers, wallets

# Public on purpose: it's printed and written in the README. That's why seeding is
# refused in production (see seed below).
DEMO_PASSWORD = "demo-password-123"  # noqa: S105  # nosec B105
ALI = "demo-ali@example.com"
SARA = "demo-sara@example.com"
YOUSSEF = "demo-youssef@example.com"
IMANE = "demo-imane@example.com"
KARIM = "demo-karim@example.com"

PEOPLE = {
    ALI: "Ali Alaoui",
    SARA: "Sara Bennani",
    YOUSSEF: "Youssef Amrani",
    IMANE: "Imane El Idrissi",
    KARIM: "Karim Tazi",
}

DAYS = 90

# Monthly salary in centimes, paid in on the 1st day of each 30-day month.
SALARIES = {ALI: 1_400_000, SARA: 1_150_000, YOUSSEF: 900_000, IMANE: 1_200_000, KARIM: 800_000}

# Every month: (sender, recipient, centimes, day of the month, note).
MONTHLY = [
    (ALI, KARIM, 400_000, 2, "Rent"),
    (SARA, IMANE, 180_000, 3, "Flat share"),
    (YOUSSEF, ALI, 50_000, 10, "Paying back the loan"),
]

# Everyone also has a savings account with a goal, and moves money into it every month,
# the day after payday: (nickname, centimes a month).
SAVINGS = {
    ALI: ("Emergency fund", 200_000),
    SARA: ("Trip to Japan", 150_000),
    YOUSSEF: ("New laptop", 80_000),
    IMANE: ("Flat deposit", 250_000),
    KARIM: ("Wedding", 100_000),
}

# Ali has one check waiting for the bank's review, so the admin pages have something.
PENDING_CHECK = (ALI, 125_000)  # 1,250.00 MAD

# The everyday payments between friends: (note, lowest and highest amount in MAD).
EVERYDAY = [
    ("Dinner at Café Clock", 120, 380),
    ("Taxi to the airport", 90, 200),
    ("Coffee", 18, 45),
    ("Groceries from Marjane", 150, 600),
    ("Cinema tickets", 70, 140),
    ("Hammam", 60, 150),
    ("Football tickets, Raja vs Wydad", 100, 300),
    ("Shared Glovo order", 60, 220),
    ("Couscous Friday", 80, 200),
    ("Weekend in Chefchaouen", 400, 900),
    ("Birthday gift", 150, 500),
    ("Padel court", 100, 240),
    ("Train tickets to Rabat", 70, 160),
    ("Internet bill share", 90, 150),
]


class SeedingRefusedError(Exception):
    """Demo users have a published password, so they must never exist in production."""


@dataclass(frozen=True)
class DemoAccount:
    email: str
    wallet_id: int
    account_type: str
    balance: int


@dataclass(frozen=True)
class Payment:
    at: datetime
    sender: str | None  # None for a salary, which is a deposit
    recipient: str  # the same as sender: into the sender's own savings account
    amount: int
    note: str


def seed(session: Session, now: datetime | None = None) -> tuple[list[DemoAccount], bool]:
    """Create the demo users once. Returns their accounts and whether anything was created.

    Running it again changes nothing: if a demo user already exists, it only reports the
    current balances. That keeps it safe to run on every `docker compose up`.
    """
    if get_settings().app_env == "production":
        raise SeedingRefusedError

    created = False
    if all(users.get_by_email(session, email) is None for email in PEOPLE):
        _create(session, now or datetime.now(UTC))
        created = True

    accounts = []
    for email in PEOPLE:
        user = users.get_by_email(session, email)
        if user is None:
            continue  # an older seed made only some of them
        views = wallets.list_for_user(session, user.id)
        accounts += [
            DemoAccount(email, view.wallet.id, view.wallet.account_type, view.balance)
            for view in views
        ]
    return accounts, created


def _create(session: Session, now: datetime) -> None:
    user_ids, wallet_ids, savings_ids = {}, {}, {}
    for email, full_name in PEOPLE.items():
        user = auth.register(session, email, DEMO_PASSWORD, full_name)
        user_ids[email] = user.id
        # Opened before the first demo payment, so "Opened" on the account page matches
        # its three months of history.
        opened = now - timedelta(days=DAYS + 1)
        wallet_ids[email] = wallets.create(
            session, user.id, "MAD", "checking", "Everyday", at=opened
        ).wallet.id
        goal, _ = SAVINGS[email]
        savings_ids[email] = wallets.create(
            session, user.id, "MAD", "savings", goal, at=opened
        ).wallet.id

    for payment in plan(now):
        if payment.sender is None:
            wallets.deposit(
                session,
                user_ids[payment.recipient],
                wallet_ids[payment.recipient],
                payment.amount,
                note=payment.note,
                at=payment.at,
            )
        else:
            transfers.transfer(
                session,
                user_ids[payment.sender],
                wallet_ids[payment.sender],
                savings_ids[payment.recipient]
                if payment.recipient == payment.sender
                else wallet_ids[payment.recipient],
                payment.amount,
                note=payment.note,
                at=payment.at,
            )

    email, amount = PENDING_CHECK
    checks.deposit(
        session,
        user_ids[email],
        wallet_ids[email],
        amount,
        check_photo(PEOPLE[email], amount, "front"),
        check_photo(PEOPLE[email], amount, "back"),
        at=now - timedelta(hours=20),
    )


def check_photo(payee: str, amount: int, side: str) -> bytes:
    """A drawn picture of a check, standing in for a phone photo."""
    image = Image.new("RGB", (900, 400), (250, 248, 240))
    draw = ImageDraw.Draw(image)
    small, large = ImageFont.load_default(size=22), ImageFont.load_default(size=34)
    ink, blue = (20, 20, 20), (60, 80, 140)
    draw.rectangle((10, 10, 889, 389), outline=blue, width=4)
    if side == "front":
        draw.text((40, 36), "Bank of the Medina (demo check, no real bank)", fill=blue, font=small)
        draw.text((40, 130), f"Pay to the order of  {payee}", fill=ink, font=large)
        draw.text((40, 200), f"MAD {amount // 100:,}.{amount % 100:02d}", fill=ink, font=large)
        draw.line((480, 320, 860, 320), fill=ink, width=2)
        draw.text((480, 330), "Signature", fill=(90, 90, 90), font=small)
    else:
        draw.text((40, 40), "For mobile deposit only", fill=ink, font=large)
        draw.text((40, 100), payee, fill=ink, font=large)
    out = io.BytesIO()
    image.save(out, format="PNG")
    return out.getvalue()


def plan(now: datetime) -> list[Payment]:
    """Every demo payment, oldest first, all before `now`. Same list on every run."""
    rng = random.Random(2026)  # noqa: S311  # nosec B311  # demo data, not security
    start = (now - timedelta(days=DAYS)).replace(hour=0, minute=0, second=0, microsecond=0)

    def moment(day: int, earliest: int = 8, latest: int = 22) -> datetime:
        return start + timedelta(
            days=day, hours=rng.randint(earliest, latest), minutes=rng.randint(0, 59)
        )

    payments: list[Payment] = []
    for month in range(DAYS // 30):
        for email, salary in SALARIES.items():
            payments.append(Payment(moment(month * 30, 6, 8), None, email, salary, "Salary"))
        for email, (_, saved) in SAVINGS.items():
            payments.append(Payment(moment(month * 30 + 1), email, email, saved, "Monthly saving"))
        for sender, recipient, amount, day, note in MONTHLY:
            payments.append(Payment(moment(month * 30 + day), sender, recipient, amount, note))

    people = list(PEOPLE)
    for day in range(DAYS + 1):
        # Ali and Sara, the accounts people log in with, are in most payments.
        for _ in range(rng.choice([1, 1, 2, 2, 3])):
            sender = rng.choice([ALI, ALI, SARA, SARA, *people])
            recipient = rng.choice([p for p in [ALI, SARA, *people] if p != sender])
            note, low, high = rng.choice(EVERYDAY)
            # Whole dirhams, sometimes with centimes, as people really split a bill.
            amount = rng.randint(low, high) * 100 + rng.choice([0, 0, 0, 50, 25])
            payments.append(Payment(moment(day), sender, recipient, amount, note))

    # Keep only what already happened, so nothing is dated in the future.
    return sorted((p for p in payments if p.at < now), key=lambda p: p.at)
