"""Monthly account statements as PDF.

Every number comes from the ledger: the opening balance is the sum of the account's
entries before the month, and each line adds one entry to it. The closing balance is
then checked against the ledger's own sum, so a statement can never disagree with it.
"""

from dataclasses import dataclass
from datetime import datetime

from fpdf import FPDF
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import LedgerEntry, Transfer, User
from app.services import people, wallets
from app.services.insights import month_bounds

BANK = "Atlas Savings & Trust"


@dataclass(frozen=True)
class Line:
    at: datetime
    description: str
    amount: int  # signed centimes
    balance: int  # after this line


@dataclass(frozen=True)
class Statement:
    holder: str
    account: str  # "Everyday, checking account 0002"
    month: str
    opening: int
    closing: int
    money_in: int
    money_out: int
    lines: list[Line]


def _sum_before(session: Session, wallet_id: int, moment: datetime) -> int:
    total = session.scalar(
        select(func.coalesce(func.sum(LedgerEntry.amount), 0)).where(
            LedgerEntry.wallet_id == wallet_id, LedgerEntry.created_at < moment
        )
    )
    return int(total or 0)


def _describe(kind: str, amount: int, other: str | None, note: str | None) -> str:
    if kind == "deposit":
        text = "Deposit"
    elif kind == "card":
        text = "Card payment"
    elif amount < 0:
        text = f"Transfer to {other}" if other else "Transfer out"
    else:
        text = f"Transfer from {other}" if other else "Transfer in"
    return f"{text}: {note}" if note else text


def build(session: Session, user_id: int, wallet_id: int, month: str) -> Statement:
    wallet = wallets.get_owned(session, user_id, wallet_id)  # 404 for anyone else's
    start, end = month_bounds(month)
    opening = _sum_before(session, wallet.id, start)
    rows = session.execute(
        select(
            LedgerEntry.created_at,
            LedgerEntry.amount,
            Transfer.kind,
            Transfer.from_wallet_id,
            Transfer.to_wallet_id,
            Transfer.note,
        )
        .join(Transfer, Transfer.id == LedgerEntry.transfer_id)
        .where(
            LedgerEntry.wallet_id == wallet.id,
            LedgerEntry.created_at >= start,
            LedgerEntry.created_at < end,
        )
        .order_by(LedgerEntry.created_at, LedgerEntry.id)
    ).all()
    others = {
        (to if amount < 0 else src) for _, amount, kind, src, to, _ in rows if kind == "transfer"
    }
    names = people.names_for_wallets(session, others)
    lines, balance, money_in, money_out = [], opening, 0, 0
    for at, amount, kind, src, to, note in rows:
        other_id = to if amount < 0 else src
        other = (names.get(other_id) or f"account {other_id:04d}") if kind == "transfer" else None
        balance += amount
        if amount > 0:
            money_in += amount
        else:
            money_out -= amount
        lines.append(Line(at, _describe(kind, amount, other, note), amount, balance))
    # The ledger is the truth: the running total must land exactly on its own sum.
    if balance != _sum_before(session, wallet.id, end):
        raise RuntimeError("statement does not match the ledger")
    holder = session.get(User, user_id)
    kind_name = "savings" if wallet.account_type == "savings" else "checking"
    account = f"{wallet.nickname or kind_name.title()}, {kind_name} account {wallet.id:04d}"
    return Statement(
        holder=(holder.full_name or holder.email) if holder else "",
        account=account,
        month=month,
        opening=opening,
        closing=balance,
        money_in=money_in,
        money_out=money_out,
        lines=lines,
    )


def _mad(centimes: int) -> str:
    sign = "-" if centimes < 0 else ""
    centimes = abs(centimes)
    return f"{sign}{centimes // 100:,}.{centimes % 100:02d}"


def _latin1(text: str) -> str:
    # The PDF's built-in fonts cover Latin-1 only; anything else becomes "?".
    return text.encode("latin-1", "replace").decode("latin-1")


def render(statement: Statement) -> bytes:
    pdf = FPDF(format="A4")
    pdf.set_title(_latin1(f"{BANK} statement {statement.month}"))
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()
    pdf.set_font("Helvetica", "B", 16)
    pdf.cell(0, 9, _latin1(BANK), new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 9)
    pdf.cell(0, 5, "Demo bank, no real money. Amounts in MAD.", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(4)
    pdf.set_font("Helvetica", "B", 11)
    pdf.cell(0, 6, _latin1(f"Statement for {statement.month}"), new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 10)
    for text in (statement.holder, statement.account):
        pdf.cell(0, 5, _latin1(text), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(3)
    for label, value in (
        ("Opening balance", statement.opening),
        ("Money in", statement.money_in),
        ("Money out", -statement.money_out),
        ("Closing balance", statement.closing),
    ):
        pdf.cell(50, 5, label)
        pdf.cell(40, 5, _mad(value), align="R", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(4)

    widths = (24, 96, 34, 34)
    pdf.set_font("Helvetica", "B", 9)
    for width, title in zip(widths, ("Date", "Description", "Amount", "Balance"), strict=True):
        pdf.cell(
            width, 6, title, border="B", align="L" if title in ("Date", "Description") else "R"
        )
    pdf.ln()
    pdf.set_font("Helvetica", "", 9)
    if not statement.lines:
        pdf.cell(0, 6, "No movements this month.", new_x="LMARGIN", new_y="NEXT")
    for line in statement.lines:
        pdf.cell(widths[0], 5, line.at.strftime("%d %b"))
        description = _latin1(line.description)
        if pdf.get_string_width(description) > widths[1] - 2:
            while pdf.get_string_width(description + "...") > widths[1] - 2:
                description = description[:-1]
            description += "..."
        pdf.cell(widths[1], 5, description)
        pdf.cell(widths[2], 5, _mad(line.amount), align="R")
        pdf.cell(widths[3], 5, _mad(line.balance), align="R", new_x="LMARGIN", new_y="NEXT")
    return bytes(pdf.output())
