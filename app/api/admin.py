"""The bank's routes, under /admin, on two routers with the role check set on each.

`router` (checks, fraud alerts, freezing, limits, audit) is for admins only. `support_router`
(customers' messages) is for support staff and admins. A support agent can read and
answer customers but can't move money or freeze accounts: least privilege, so a stolen
support login does far less harm than a stolen admin one.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Query, status
from fastapi.responses import Response

from app.api.checks import check_not_found, photo_response
from app.api.deps import Claims, CurrentUser, SessionDep
from app.api.errors import ApiError
from app.models import Check, FraudAlert, User
from app.schemas.admin import (
    AlertOut,
    AuditEntryOut,
    DailyLimitOut,
    DailyLimitRequest,
    ReviewRequest,
    WalletStatusOut,
)
from app.schemas.checks import AdminCheckOut, RejectCheckRequest
from app.schemas.messages import ConversationOut, MessageIn, MessageOut
from app.security.tokens import AccessClaims
from app.services import admin, checks, messages, wallets


def _two_factor(claims: AccessClaims) -> None:
    # Staff can see customers' messages and admins can freeze anyone's money: a stolen
    # password alone must not be enough.
    if not claims.used_two_factor:
        raise ApiError(
            status.HTTP_403_FORBIDDEN,
            "two_factor_login_required",
            "Admin routes need a login with a 2FA code",
        )


def require_admin(user: CurrentUser, claims: Claims) -> User:
    """Function-level authorization (OWASP API5): checked once, for the whole router, so
    a new admin route can't be added without it."""
    if not user.is_admin:
        raise ApiError(status.HTTP_403_FORBIDDEN, "forbidden", "Admins only")
    _two_factor(claims)
    return user


def require_staff(user: CurrentUser, claims: Claims) -> User:
    """Support staff or an admin, logged in with 2FA."""
    if not user.is_staff:
        raise ApiError(status.HTTP_403_FORBIDDEN, "forbidden", "Bank staff only")
    _two_factor(claims)
    return user


Admin = Annotated[User, Depends(require_admin)]
Staff = Annotated[User, Depends(require_staff)]

router = APIRouter(prefix="/admin", tags=["admin"], dependencies=[Depends(require_admin)])
support_router = APIRouter(prefix="/admin", tags=["support"], dependencies=[Depends(require_staff)])


def _alert_out(alert: FraudAlert, email: str) -> AlertOut:
    return AlertOut(
        id=alert.id,
        created_at=alert.created_at,
        rule=alert.rule,
        user_id=alert.user_id,
        user_email=email,
        wallet_id=alert.wallet_id,
        transfer_id=alert.transfer_id,
        details=alert.details,
        reviewed_at=alert.reviewed_at,
        reviewed_by=alert.reviewed_by,
        resolution=alert.resolution,
    )


def _wallet_not_found() -> ApiError:
    return ApiError(status.HTTP_404_NOT_FOUND, "wallet_not_found", "Wallet not found")


@router.get("/alerts")
def list_alerts(
    session: SessionDep,
    alert_status: Annotated[admin.AlertStatus, Query(alias="status")] = "open",
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[AlertOut]:
    """Fraud alerts, newest first. Open ones by default."""
    rows = admin.list_alerts(session, alert_status, limit, offset)
    return [_alert_out(alert, email) for alert, email in rows]


@router.post("/alerts/{alert_id}/review")
def review_alert(
    alert_id: int, body: ReviewRequest, admin_user: Admin, session: SessionDep
) -> AlertOut:
    """Close an alert as dismissed or confirmed, and optionally freeze the wallet."""
    try:
        alert = admin.review_alert(
            session, admin_user.id, alert_id, body.resolution, body.freeze_wallet
        )
    except admin.AlertNotFoundError:
        raise ApiError(status.HTTP_404_NOT_FOUND, "alert_not_found", "Alert not found") from None
    except admin.AlertAlreadyReviewedError:
        raise ApiError(
            status.HTTP_409_CONFLICT, "alert_already_reviewed", "Alert was already reviewed"
        ) from None
    except admin.WalletNotFoundError:
        raise _wallet_not_found() from None
    owner = session.get(User, alert.user_id)
    return _alert_out(alert, owner.email if owner else "")


@router.post("/wallets/{wallet_id}/freeze")
def freeze_wallet(wallet_id: int, admin_user: Admin, session: SessionDep) -> WalletStatusOut:
    """Stop all money going in or out of a wallet."""
    try:
        wallet = admin.set_wallet_status(session, admin_user.id, wallet_id, "frozen")
    except admin.WalletNotFoundError:
        raise _wallet_not_found() from None
    return WalletStatusOut.model_validate(wallet)


@router.post("/wallets/{wallet_id}/unfreeze")
def unfreeze_wallet(wallet_id: int, admin_user: Admin, session: SessionDep) -> WalletStatusOut:
    try:
        wallet = admin.set_wallet_status(session, admin_user.id, wallet_id, "active")
    except admin.WalletNotFoundError:
        raise _wallet_not_found() from None
    return WalletStatusOut.model_validate(wallet)


@router.put("/wallets/{wallet_id}/daily-limit")
def set_daily_limit(
    wallet_id: int, body: DailyLimitRequest, admin_user: Admin, session: SessionDep
) -> DailyLimitOut:
    """Set how much one account may send to other people in 24 hours (null: the default)."""
    try:
        wallet = admin.set_daily_limit(session, admin_user.id, wallet_id, body.daily_limit)
    except admin.WalletNotFoundError:
        raise _wallet_not_found() from None
    return DailyLimitOut(
        id=wallet.id,
        daily_limit=wallets.daily_limit(wallet),
        custom=wallet.daily_limit is not None,
    )


@router.get("/audit")
def read_audit_log(
    session: SessionDep,
    user_id: int | None = None,
    action: Annotated[str | None, Query(max_length=50)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[AuditEntryOut]:
    """The audit log, newest first, filtered by user or action."""
    entries = admin.read_audit_log(session, user_id, action, limit, offset)
    return [AuditEntryOut.model_validate(entry) for entry in entries]


# Check deposits


def _check_out(check: Check, session: SessionDep) -> AdminCheckOut:
    owner = session.get(User, check.user_id)
    return AdminCheckOut(
        id=check.id,
        wallet_id=check.wallet_id,
        amount=check.amount,
        status=check.status,
        rejection_reason=check.rejection_reason,
        created_at=check.created_at,
        reviewed_at=check.reviewed_at,
        user_id=check.user_id,
        user_email=owner.email if owner else "",
    )


def _already_reviewed() -> ApiError:
    return ApiError(
        status.HTTP_409_CONFLICT, "check_already_reviewed", "This check was already reviewed"
    )


@router.get("/checks")
def list_checks(
    session: SessionDep,
    check_status: Annotated[checks.CheckStatus, Query(alias="status")] = "pending",
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[AdminCheckOut]:
    """Check deposits to review (oldest first), or already approved or rejected ones."""
    found = checks.list_for_review(session, check_status, limit, offset)
    return [_check_out(check, session) for check in found]


@router.get("/checks/{check_id}/{side}", response_class=Response)
def check_photo(check_id: int, side: checks.Side, session: SessionDep) -> Response:
    try:
        return photo_response(checks.photo(session, check_id, side, user_id=None))
    except checks.CheckNotFoundError:
        raise check_not_found() from None


@router.post("/checks/{check_id}/approve")
def approve_check(check_id: int, admin_user: Admin, session: SessionDep) -> AdminCheckOut:
    """Credit the check to its account. Works once: a second approval gets 409."""
    try:
        return _check_out(checks.approve(session, admin_user.id, check_id), session)
    except checks.CheckNotFoundError:
        raise check_not_found() from None
    except checks.AlreadyReviewedError:
        raise _already_reviewed() from None
    except wallets.WalletNotActiveError:
        raise ApiError(
            status.HTTP_409_CONFLICT, "wallet_not_active", "The account is frozen"
        ) from None


@router.post("/checks/{check_id}/reject")
def reject_check(
    check_id: int, body: RejectCheckRequest, admin_user: Admin, session: SessionDep
) -> AdminCheckOut:
    """Refuse a check, with a reason the customer sees. No money moves."""
    try:
        return _check_out(checks.reject(session, admin_user.id, check_id, body.reason), session)
    except checks.CheckNotFoundError:
        raise check_not_found() from None
    except checks.AlreadyReviewedError:
        raise _already_reviewed() from None


# Secure messages: support staff and admins


@support_router.get("/messages")
def list_conversations(
    session: SessionDep, limit: Annotated[int, Query(ge=1, le=100)] = 50
) -> list[ConversationOut]:
    """Customers who wrote to the bank, those waiting for an answer first."""
    return [ConversationOut.model_validate(c) for c in messages.conversations(session, limit)]


@support_router.get("/messages/{customer_id}")
def read_conversation(customer_id: int, session: SessionDep) -> list[MessageOut]:
    return [MessageOut.model_validate(m) for m in messages.conversation(session, customer_id)]


@support_router.post("/messages/{customer_id}", status_code=status.HTTP_201_CREATED)
def answer_customer(
    customer_id: int, body: MessageIn, staff: Staff, session: SessionDep
) -> MessageOut:
    """Answer a customer, for the bank."""
    try:
        message = messages.answer(session, staff.id, customer_id, body.body)
    except messages.CustomerNotFoundError:
        raise ApiError(
            status.HTTP_404_NOT_FOUND, "customer_not_found", "Customer not found"
        ) from None
    return MessageOut.model_validate(message)
