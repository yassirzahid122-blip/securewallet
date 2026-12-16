"""Admin routes. Every one of them goes through require_admin, set on the router."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query, status

from app.api.deps import Claims, CurrentUser, SessionDep
from app.api.errors import ApiError
from app.models import FraudAlert, User
from app.schemas.admin import AlertOut, AuditEntryOut, ReviewRequest, WalletStatusOut
from app.services import admin


def require_admin(user: CurrentUser, claims: Claims) -> User:
    """Function-level authorization (OWASP API5): checked once, for the whole router, so
    a new admin route can't be added without it."""
    if not user.is_admin:
        raise ApiError(status.HTTP_403_FORBIDDEN, "forbidden", "Admins only")
    # An admin can freeze anyone's money: a stolen admin password must not be enough.
    if not claims.used_two_factor:
        raise ApiError(
            status.HTTP_403_FORBIDDEN,
            "two_factor_login_required",
            "Admin routes need a login with a 2FA code",
        )
    return user


Admin = Annotated[User, Depends(require_admin)]

router = APIRouter(prefix="/admin", tags=["admin"], dependencies=[Depends(require_admin)])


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
