"""Scheduled and recurring transfers: the customer's plans, and the worker that pays them.

Dates are UTC calendar dates. A schedule is paid on its date by the first worker pass of
that day; the money still moves through transfers.transfer, so the balance check, the
daily limit, frozen accounts and the fraud rules all apply exactly as for a payment made
by hand.
"""

import calendar
import logging
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import ScheduledRun, ScheduledTransfer, Transfer, User
from app.repositories import wallets as wallet_repo
from app.security import audit
from app.services import transfers, wallets

log = logging.getLogger(__name__)

# Enough for rent, savings and a few bills; a cap so a script can't plan thousands.
MAX_ACTIVE = 20


class ScheduleNotFoundError(Exception):
    pass


class ScheduleRecipientError(Exception):
    """No customer account has this number, or it's the account the money leaves."""


class StartDateError(Exception):
    pass


class ScheduleLimitError(Exception):
    pass


def today() -> date:
    return datetime.now(UTC).date()


def next_date(frequency: str, current: date, day_of_month: int) -> date | None:
    """The date after `current` on which the schedule is due, or None for a one-off."""
    if frequency == "weekly":
        return current + timedelta(days=7)
    if frequency == "monthly":
        year, month = (
            (current.year + 1, 1) if current.month == 12 else (current.year, current.month + 1)
        )
        # A schedule on the 31st pays on the last day of shorter months.
        last_day = calendar.monthrange(year, month)[1]
        return date(year, month, min(day_of_month, last_day))
    return None


def _advance(schedule: ScheduledTransfer, run_on: date, now: date) -> None:
    """Move the schedule past `run_on`. Missed dates (the worker was down) are skipped,
    not paid all at once: a customer back from a week offline shouldn't see four weekly
    payments leave together."""
    following = next_date(schedule.frequency, run_on, schedule.day_of_month)
    while following is not None and following <= now:
        following = next_date(schedule.frequency, following, schedule.day_of_month)
    if following is None:
        schedule.status = "completed"
    else:
        schedule.next_run_on = following


@dataclass(frozen=True)
class ScheduleView:
    schedule: ScheduledTransfer
    runs: Sequence[ScheduledRun]  # newest first


def _owned(session: Session, user_id: int, schedule_id: int) -> ScheduledTransfer:
    schedule = session.get(ScheduledTransfer, schedule_id)
    if schedule is None or schedule.user_id != user_id:
        raise ScheduleNotFoundError
    return schedule


def _runs(session: Session, schedule_id: int, limit: int = 5) -> Sequence[ScheduledRun]:
    return session.scalars(
        select(ScheduledRun)
        .where(ScheduledRun.schedule_id == schedule_id)
        .order_by(ScheduledRun.run_on.desc())
        .limit(limit)
    ).all()


def create(
    session: Session,
    user_id: int,
    from_wallet_id: int,
    to_wallet_id: int,
    amount: int,
    frequency: str,
    start_on: date,
    note: str | None = None,
) -> ScheduleView:
    wallets.get_owned(session, user_id, from_wallet_id)  # 404 for someone else's account
    recipient = wallet_repo.get(session, to_wallet_id)
    if recipient is None or recipient.kind != "user" or to_wallet_id == from_wallet_id:
        raise ScheduleRecipientError
    if start_on < today():
        raise StartDateError
    # Locked like opening an account, so two quick requests can't both pass the count.
    session.get(User, user_id, with_for_update=True)
    active = session.scalars(
        select(ScheduledTransfer.id).where(
            ScheduledTransfer.user_id == user_id, ScheduledTransfer.status == "active"
        )
    ).all()
    if len(active) >= MAX_ACTIVE:
        session.rollback()
        raise ScheduleLimitError
    schedule = ScheduledTransfer(
        user_id=user_id,
        from_wallet_id=from_wallet_id,
        to_wallet_id=to_wallet_id,
        amount=amount,
        note=note,
        frequency=frequency,
        day_of_month=start_on.day,
        next_run_on=start_on,
        status="active",
    )
    session.add(schedule)
    session.flush()
    audit.record(
        session,
        "schedule.created",
        user_id,
        {"schedule_id": schedule.id, "amount": amount, "frequency": frequency},
    )
    session.commit()
    return ScheduleView(schedule, [])


def list_for_user(session: Session, user_id: int) -> list[ScheduleView]:
    schedules = session.scalars(
        select(ScheduledTransfer)
        .where(ScheduledTransfer.user_id == user_id)
        .order_by(ScheduledTransfer.status, ScheduledTransfer.next_run_on, ScheduledTransfer.id)
    ).all()
    return [ScheduleView(s, _runs(session, s.id)) for s in schedules]


def cancel(session: Session, user_id: int, schedule_id: int) -> ScheduleView:
    """Stop a schedule. It's kept, with its runs, so the customer still sees what it paid."""
    schedule = _owned(session, user_id, schedule_id)
    # Locked so a worker paying it right now finishes first; the next pass sees "cancelled".
    session.refresh(schedule, with_for_update=True)
    if schedule.status == "active":
        schedule.status = "cancelled"
        audit.record(session, "schedule.cancelled", user_id, {"schedule_id": schedule_id})
    session.commit()
    return ScheduleView(schedule, _runs(session, schedule_id))


@dataclass
class RunSummary:
    paid: int = 0
    failed: int = 0


# What a scheduled payment can run into. Each is saved on the run as an error code.
_FAILURES: dict[type[Exception], str] = {
    transfers.InsufficientFundsError: "insufficient_funds",
    transfers.DailyLimitError: "daily_limit_exceeded",
    transfers.RecipientNotFoundError: "recipient_not_found",
    transfers.CurrencyMismatchError: "currency_mismatch",
    wallets.WalletNotActiveError: "wallet_frozen",
    wallets.WalletNotFoundError: "wallet_not_found",
}


def _next_due(session: Session, now: date) -> ScheduledTransfer | None:
    # SKIP LOCKED: a schedule another worker is paying right now is passed over instead of
    # waited for. Two workers then share the due schedules, and never pay the same one.
    return session.scalars(
        select(ScheduledTransfer)
        .where(ScheduledTransfer.status == "active", ScheduledTransfer.next_run_on <= now)
        .order_by(ScheduledTransfer.next_run_on, ScheduledTransfer.id)
        .limit(1)
        .with_for_update(skip_locked=True)
        .execution_options(populate_existing=True)
    ).first()


def _record_failure(
    session: Session, schedule_id: int, run_on: date, error: str, now: date
) -> bool:
    """Save a failed run in a transaction of its own (the transfer's was rolled back)."""
    schedule = session.get(
        ScheduledTransfer, schedule_id, with_for_update=True, populate_existing=True
    )
    if schedule is None or schedule.status != "active" or schedule.next_run_on != run_on:
        session.rollback()  # cancelled meanwhile, or another worker already handled it
        return False
    session.add(ScheduledRun(schedule_id=schedule_id, run_on=run_on, status="failed", error=error))
    _advance(schedule, run_on, now)
    audit.record(
        session,
        "schedule.run_failed",
        schedule.user_id,
        {"schedule_id": schedule_id, "run_on": run_on.isoformat(), "error": error},
    )
    session.commit()
    return True


def _skip_handled_date(session: Session, schedule_id: int, run_on: date, now: date) -> None:
    schedule = session.get(
        ScheduledTransfer, schedule_id, with_for_update=True, populate_existing=True
    )
    if schedule is not None and schedule.status == "active" and schedule.next_run_on == run_on:
        _advance(schedule, run_on, now)
    session.commit()


def run_due(session: Session, now: date | None = None) -> RunSummary:
    """Pay every schedule due on or before `now`. Safe to run from several workers at once,
    and to run again after a crash: each (schedule, date) is paid at most once."""
    now = now or today()
    summary = RunSummary()
    while (schedule := _next_due(session, now)) is not None:
        schedule_id, run_on = schedule.id, schedule.next_run_on

        def mark_paid(
            movement: Transfer, schedule: ScheduledTransfer = schedule, run_on: date = run_on
        ) -> None:
            # Runs inside the transfer's transaction: the run row, the new next date and
            # the money all commit together, or none of them do.
            session.add(
                ScheduledRun(
                    schedule_id=schedule.id, run_on=run_on, status="paid", transfer_id=movement.id
                )
            )
            _advance(schedule, run_on, now)
            session.flush()

        try:
            transfers.transfer(
                session,
                schedule.user_id,
                schedule.from_wallet_id,
                schedule.to_wallet_id,
                schedule.amount,
                before_commit=mark_paid,
                note=schedule.note,
            )
            summary.paid += 1
        except IntegrityError:
            # The run row for this date already exists: it was paid before, so this second
            # payment was rolled back and nothing moved. Step past the date so the loop
            # doesn't pick it up again.
            session.rollback()
            _skip_handled_date(session, schedule_id, run_on, now)
        except tuple(_FAILURES) as error:
            session.rollback()
            if _record_failure(session, schedule_id, run_on, _FAILURES[type(error)], now):
                summary.failed += 1
        except Exception:
            # Anything unexpected: leave this schedule for the next pass, keep the worker up.
            session.rollback()
            log.exception("scheduled transfer failed", extra={"schedule_id": schedule_id})
            break
    return summary
