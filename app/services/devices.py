"""The devices a user logs in from, for the "new device, then a large transfer" rule."""

import hashlib
from datetime import timedelta

from sqlalchemy import exists, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models import UserDevice
from app.security.audit import client_var


def current_fingerprint() -> str:
    client = client_var.get()
    user_agent = client.user_agent if client and client.user_agent else "unknown"
    return hashlib.sha256(user_agent.encode()).hexdigest()


def record_login(session: Session, user_id: int) -> None:
    """Remember the device of a successful login. The caller commits."""
    # INSERT ... ON CONFLICT: one statement that adds the device or, if the user already
    # has it, updates last_seen_at. No "check, then insert" race between two logins.
    statement = insert(UserDevice).values(user_id=user_id, fingerprint=current_fingerprint())
    session.execute(
        statement.on_conflict_do_update(
            index_elements=["user_id", "fingerprint"], set_={"last_seen_at": func.now()}
        )
    )


def is_new_device(session: Session, user_id: int, hours: int) -> bool:
    """True if this request comes from a device first seen in the last `hours`, or never
    seen at a login at all, while the user also has older devices.

    A brand-new account's only device is not "new": there is nothing to compare it to.
    """
    device_seen_at = session.scalar(
        select(UserDevice.first_seen_at).where(
            UserDevice.user_id == user_id, UserDevice.fingerprint == current_fingerprint()
        )
    )
    if device_seen_at is None:
        # An access token used from a device that never logged in: any device the user
        # does have is older than this one.
        has_older = exists().where(UserDevice.user_id == user_id)
    else:
        recently_seen = session.scalar(select(func.now() - timedelta(hours=hours) < device_seen_at))
        if not recently_seen:
            return False
        has_older = exists().where(
            UserDevice.user_id == user_id, UserDevice.first_seen_at < device_seen_at
        )
    return bool(session.scalar(select(has_older)))
