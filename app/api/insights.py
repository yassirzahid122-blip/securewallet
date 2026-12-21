"""Spending insights across all your accounts."""

from typing import Annotated

from fastapi import APIRouter, Query
from pydantic import BaseModel

from app.api.deps import CurrentUser, SessionDep
from app.services import insights

router = APIRouter(prefix="/insights", tags=["insights"])


class CategoryOut(BaseModel):
    name: str
    amount: int
    count: int


class MonthSummaryOut(BaseModel):
    month: str
    money_in: int
    money_out: int
    categories: list[CategoryOut]


Month = Annotated[str | None, Query(pattern=r"^20[0-9]{2}-(0[1-9]|1[0-2])$", description="YYYY-MM")]


@router.get("")
def month_insights(user: CurrentUser, session: SessionDep, month: Month = None) -> MonthSummaryOut:
    """Money in and out for one month (default: this one), and where the money went.

    Moves between your own accounts are left out: putting money in savings isn't spending.
    """
    summary = insights.month_summary(session, user.id, month or insights.current_month())
    return MonthSummaryOut(
        month=summary.month,
        money_in=summary.money_in,
        money_out=summary.money_out,
        categories=[
            CategoryOut(name=c.name, amount=c.amount, count=c.count) for c in summary.categories
        ],
    )
