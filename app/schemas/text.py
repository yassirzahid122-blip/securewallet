"""Short free text that people type: names and payment notes."""

from typing import Annotated

from pydantic import StringConstraints


def plain_text(max_length: int) -> object:
    """Trimmed, 1 to `max_length` characters, with no control characters.

    A newline or a NUL byte in a name or a note only ever serves to break a log line, a
    CSV export or a receipt, so they're refused rather than stored.
    """
    return StringConstraints(
        strip_whitespace=True, min_length=1, max_length=max_length, pattern=r"^[^\x00-\x1f\x7f]+$"
    )


FullName = Annotated[str, plain_text(80)]
Note = Annotated[str, plain_text(140)]
Nickname = Annotated[str, plain_text(40)]
Reason = Annotated[str, plain_text(200)]
# A message may have line breaks, so only the other control characters are refused.
MessageText = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=1000,
        pattern=r"^[^\x00-\x09\x0b-\x1f\x7f]+$",
    ),
]
