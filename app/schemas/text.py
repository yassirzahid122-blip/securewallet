"""Short free text that people type: names and payment notes."""

from typing import Annotated

from pydantic import StringConstraints

# Unicode direction overrides (U+202A to U+202E, U+2066 to U+2069) make text display in a
# different order than it's stored: "Mom" on screen can hide other characters, the trick
# behind "Trojan Source" attacks. Names and notes are shown to other people, so they go.
BIDI_CONTROLS = "\u202a-\u202e\u2066-\u2069"


def plain_text(max_length: int) -> object:
    """Trimmed, 1 to `max_length` characters, with no control characters.

    A newline or a NUL byte in a name or a note only ever serves to break a log line, a
    CSV export or a receipt, so they're refused rather than stored, like the direction
    overrides above.
    """
    return StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=max_length,
        pattern=rf"^[^\x00-\x1f\x7f{BIDI_CONTROLS}]+$",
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
        pattern=rf"^[^\x00-\x09\x0b-\x1f\x7f{BIDI_CONTROLS}]+$",
    ),
]
