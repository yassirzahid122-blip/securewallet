"""Spending insights: a month's money out, grouped into categories.

Categories come from simple keyword rules on the payment note, in order: the first rule
that matches wins, so "Train tickets" is Transport before "tickets" can make it Going
out. No machine learning: rules anyone can read and test are enough for a demo bank,
and they never guess differently from one run to the next.
"""

import re
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Transfer, Wallet

RULES: list[tuple[str, tuple[str, ...]]] = [
    ("Housing", ("rent", "flat", "loyer", "apartment")),
    ("Transport", ("taxi", "train", "bus", "tram", "fuel", "petrol", "oncf")),
    ("Bills", ("bill", "internet", "electricity", "water", "phone")),
    (
        "Food and drink",
        (
            "dinner",
            "lunch",
            "coffee",
            "café",
            "cafe",
            "restaurant",
            "groceries",
            "marjane",
            "carrefour",
            "glovo",
            "couscous",
            "pizza",
        ),
    ),
    ("Going out", ("cinema", "football", "padel", "hammam", "weekend", "concert", "tickets")),
    ("Gifts", ("gift", "birthday", "wedding")),
]


def categorize(kind: str, note: str | None) -> str:
    """The category of one payment out. Without a matching word: Shopping for a card
    payment, Other people for a transfer."""
    words = (note or "").lower()
    for category, keywords in RULES:
        if any(re.search(rf"\b{re.escape(k)}", words) for k in keywords):
            return category
    return "Shopping" if kind == "card" else "Other people"


@dataclass(frozen=True)
class Category:
    name: str
    amount: int  # centimes
    count: int


@dataclass(frozen=True)
class MonthSummary:
    month: str  # "2026-12"
    money_in: int
    money_out: int
    categories: list[Category]  # largest first


def month_bounds(month: str) -> tuple[datetime, datetime]:
    """'2026-12' -> (1 Dec 2026 00:00 UTC, 1 Jan 2027 00:00 UTC)."""
    start = datetime.strptime(month, "%Y-%m").replace(tzinfo=UTC)
    end = (
        start.replace(year=start.year + 1, month=1)
        if start.month == 12
        else start.replace(month=start.month + 1)
    )
    return start, end


def current_month() -> str:
    return datetime.now(UTC).strftime("%Y-%m")


def month_summary(session: Session, user_id: int, month: str) -> MonthSummary:
    start, end = month_bounds(month)
    own = set(session.scalars(select(Wallet.id).where(Wallet.user_id == user_id)).all())
    rows = (
        session.execute(
            select(
                Transfer.kind,
                Transfer.from_wallet_id,
                Transfer.to_wallet_id,
                Transfer.amount,
                Transfer.note,
            ).where(
                (Transfer.from_wallet_id.in_(own)) | (Transfer.to_wallet_id.in_(own)),
                Transfer.created_at >= start,
                Transfer.created_at < end,
            )
        ).all()
        if own
        else []
    )
    money_in = money_out = 0
    totals: dict[str, list[int]] = {}
    for kind, source, target, amount, note in rows:
        if source in own and target in own:
            continue  # between your own accounts: saving, not spending
        if target in own:
            money_in += amount
            continue
        money_out += amount
        bucket = totals.setdefault(categorize(kind, note), [0, 0])
        bucket[0] += amount
        bucket[1] += 1
    categories = sorted(
        (Category(name, amount, count) for name, (amount, count) in totals.items()),
        key=lambda c: (-c.amount, c.name),
    )
    return MonthSummary(month, money_in, money_out, categories)
