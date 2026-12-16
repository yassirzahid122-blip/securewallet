"""The audit log: one row per security-relevant event.

Logs (app/logs.py) are for debugging and may be rotated away; the audit log is a record
kept in the database, that nobody can edit, to answer "who did this, and when?"
"""

from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any

from sqlalchemy.orm import Session

from app.logs import request_id_var
from app.models import AuditEntry


@dataclass(frozen=True)
class Client:
    ip: str | None
    user_agent: str | None


# Set by the request middleware, like the request ID, so services can record who did
# something without every function passing the request along.
client_var: ContextVar[Client | None] = ContextVar("client", default=None)


def record(
    session: Session,
    action: str,
    user_id: int | None,
    details: dict[str, Any] | None = None,
) -> None:
    """Add an audit entry to the current transaction.

    The caller commits: the entry is saved together with what it describes (a transfer
    and its audit row both exist, or neither does).
    """
    client = client_var.get()
    session.add(
        AuditEntry(
            user_id=user_id,
            action=action,
            ip=client.ip if client else None,
            user_agent=client.user_agent[:255] if client and client.user_agent else None,
            request_id=request_id_var.get(),
            details=details or {},
        )
    )
