"""Scheduled and recurring transfers. The worker (python -m app.cli run-scheduled) pays them."""

from fastapi import APIRouter, status

from app.api.deps import CurrentUser, SessionDep
from app.api.errors import ApiError
from app.schemas.schedules import ScheduledRunOut, ScheduleIn, ScheduleOut
from app.services import schedules, wallets
from app.services.schedules import ScheduleView

router = APIRouter(prefix="/scheduled-transfers", tags=["scheduled transfers"])


def _out(view: ScheduleView) -> ScheduleOut:
    s = view.schedule
    return ScheduleOut(
        id=s.id,
        from_wallet_id=s.from_wallet_id,
        to_wallet_id=s.to_wallet_id,
        amount=s.amount,
        note=s.note,
        frequency=s.frequency,
        status=s.status,
        next_run_on=s.next_run_on if s.status == "active" else None,
        created_at=s.created_at,
        runs=[ScheduledRunOut.model_validate(r) for r in view.runs],
    )


@router.post("", status_code=status.HTTP_201_CREATED)
def create_schedule(body: ScheduleIn, user: CurrentUser, session: SessionDep) -> ScheduleOut:
    """Plan a transfer for a later date, once or every week or month.

    It's paid by the worker on that date (UTC), with the same checks as any transfer:
    if the money isn't there, that payment fails and the schedule carries on.
    """
    try:
        view = schedules.create(
            session,
            user.id,
            body.from_wallet_id,
            body.to_wallet_id,
            body.amount,
            body.frequency,
            body.start_on,
            body.note,
        )
    except wallets.WalletNotFoundError:
        raise ApiError(status.HTTP_404_NOT_FOUND, "wallet_not_found", "Wallet not found") from None
    except schedules.ScheduleRecipientError:
        raise ApiError(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "invalid_recipient",
            "No other account has this number",
        ) from None
    except schedules.StartDateError:
        raise ApiError(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "start_in_past",
            "The first payment must be today or later",
        ) from None
    except schedules.ScheduleLimitError:
        raise ApiError(
            status.HTTP_409_CONFLICT,
            "schedule_limit",
            f"You can have up to {schedules.MAX_ACTIVE} active scheduled transfers",
        ) from None
    return _out(view)


@router.get("")
def list_schedules(user: CurrentUser, session: SessionDep) -> list[ScheduleOut]:
    return [_out(v) for v in schedules.list_for_user(session, user.id)]


@router.post("/{schedule_id}/cancel")
def cancel_schedule(schedule_id: int, user: CurrentUser, session: SessionDep) -> ScheduleOut:
    """Stop future payments. Past runs stay listed."""
    try:
        return _out(schedules.cancel(session, user.id, schedule_id))
    except schedules.ScheduleNotFoundError:
        raise ApiError(
            status.HTTP_404_NOT_FOUND, "schedule_not_found", "Scheduled transfer not found"
        ) from None
