"""A user's own security events ("Chrome on Windows, today 14:02"), read from the audit log.

Seeing your own sign-ins is how people notice a stranger in their account. The rows come
straight from the insert-only audit log, filtered to the logged-in user's id, so a user
sees only their own events and nobody can edit what they show.
"""

from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AuditEntry

# Only events a user can act on. "wallet.created" or "deposit.created" are already in
# the wallet history; listing them here would bury the sign-ins.
SECURITY_ACTIONS = (
    "login.succeeded",
    "login.failed",
    "login.refused_locked",
    "account.locked",
    "password.changed",
    "password.change_failed",
    "two_factor.enabled",
    "two_factor.disabled",
    "logout.all_devices",
    "token.reuse_detected",
)


def recent(session: Session, user_id: int, limit: int) -> Sequence[AuditEntry]:
    return session.scalars(
        select(AuditEntry)
        .where(AuditEntry.user_id == user_id, AuditEntry.action.in_(SECURITY_ACTIONS))
        # Uses the (user_id, id) index; id order is insert order, newest first.
        .order_by(AuditEntry.id.desc())
        .limit(limit)
    ).all()
