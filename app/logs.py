"""Structured logs and request IDs.

Every request gets an ID. It is sent back in the `X-Request-ID` header and in every error
body, and it is added to every log line written while that request runs. When a user
reports "my transfer failed, request 3f2a...", one search finds everything that happened.
"""

import json
import logging
import logging.config
import re
import uuid
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any

# A ContextVar holds one value per request, even with many requests running at once in
# different threads: each request sees only its own ID.
request_id_var: ContextVar[str | None] = ContextVar("request_id", default=None)

# Accept a client's ID only if it is short and plain, so nothing odd ends up in our logs.
_SAFE_ID = re.compile(r"^[A-Za-z0-9._-]{1,64}$")

# Attributes every LogRecord has; anything else was passed with `extra=` and is logged too.
_STANDARD = set(logging.makeLogRecord({}).__dict__) | {"message", "asctime", "request_id"}
# Uvicorn adds a copy of its message with terminal colour codes: noise in JSON logs.
_STANDARD.add("color_message")


def new_request_id(incoming: str | None) -> str:
    if incoming and _SAFE_ID.match(incoming):
        return incoming
    return uuid.uuid4().hex


_base_record_factory = logging.getLogRecordFactory()


def _record_with_request_id(*args: Any, **kwargs: Any) -> logging.LogRecord:
    """Stamps the current request's ID on every log record when it is created.

    Doing it here, rather than in one handler, means every handler sees the ID: the JSON
    output, pytest's log capture, or any log shipper added later.
    """
    record = _base_record_factory(*args, **kwargs)
    record.request_id = request_id_var.get()
    return record


class JsonFormatter(logging.Formatter):
    """One JSON object per line: easy to search and to load into a log tool."""

    def format(self, record: logging.LogRecord) -> str:
        entry: dict[str, Any] = {
            "time": datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "request_id": getattr(record, "request_id", None),
        }
        entry.update({k: v for k, v in record.__dict__.items() if k not in _STANDARD})
        if record.exc_info:
            entry["exception"] = self.formatException(record.exc_info)
        return json.dumps(entry, default=str)


def setup_logging(level: str = "INFO") -> None:
    logging.setLogRecordFactory(_record_with_request_id)
    logging.config.dictConfig(
        {
            "version": 1,
            "disable_existing_loggers": False,
            "formatters": {"json": {"()": JsonFormatter}},
            "handlers": {
                "stdout": {
                    "class": "logging.StreamHandler",
                    "formatter": "json",
                    "stream": "ext://sys.stdout",
                }
            },
            "root": {"handlers": ["stdout"], "level": level},
            # Uvicorn's own loggers go through the same JSON handler. Its access log is
            # replaced by ours, which carries the request ID and the duration.
            "loggers": {
                "uvicorn": {"handlers": [], "propagate": True},
                "uvicorn.error": {"handlers": [], "propagate": True},
                "uvicorn.access": {"handlers": [], "propagate": False, "level": "WARNING"},
            },
        }
    )
