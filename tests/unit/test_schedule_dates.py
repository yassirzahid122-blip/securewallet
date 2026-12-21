"""When a scheduled transfer is due next."""

from datetime import date

import pytest

from app.models import ScheduledTransfer
from app.services.schedules import _advance, next_date


@pytest.mark.parametrize(
    ("current", "day", "expected"),
    [
        (date(2026, 1, 15), 15, date(2026, 2, 15)),
        (date(2026, 1, 31), 31, date(2026, 2, 28)),  # no 31 February: the last day
        (date(2026, 2, 28), 31, date(2026, 3, 31)),  # and back to the 31st after it
        (date(2028, 1, 31), 31, date(2028, 2, 29)),  # leap year
        (date(2026, 12, 5), 5, date(2027, 1, 5)),  # over the new year
    ],
)
def test_monthly_keeps_its_day(current: date, day: int, expected: date) -> None:
    assert next_date("monthly", current, day) == expected


def test_weekly_is_seven_days_later_and_once_has_no_next() -> None:
    assert next_date("weekly", date(2026, 12, 28), 28) == date(2027, 1, 4)
    assert next_date("once", date(2026, 12, 28), 28) is None


def _schedule(frequency: str, on: date) -> ScheduledTransfer:
    return ScheduledTransfer(
        frequency=frequency, day_of_month=on.day, next_run_on=on, status="active"
    )


def test_missed_dates_are_skipped_not_paid_all_at_once() -> None:
    schedule = _schedule("weekly", date(2026, 12, 1))

    _advance(schedule, date(2026, 12, 1), now=date(2026, 12, 21))

    assert schedule.next_run_on == date(2026, 12, 22)  # 8, 15 and 21... skipped, next is 22


def test_a_one_off_is_completed_after_its_run() -> None:
    schedule = _schedule("once", date(2026, 12, 21))

    _advance(schedule, date(2026, 12, 21), now=date(2026, 12, 21))

    assert schedule.status == "completed"
