"""Split an mbox stream into raw messages.

    From 17@xxx Mon Jan 01 10:00:00 +0000 2024   ← separator, dropped
    Subject: Hi

    >From here on…                               ← unescaped to "From here on…"
                                                 ← blank line, dropped
    From 18@xxx …
"""
import re
from collections.abc import Iterator
from dataclasses import dataclass
from typing import IO

# Date required: a body line may also start with "From ".
_SEPARATOR = re.compile(
    rb"From .*[A-Z][a-z]{2} [A-Z][a-z]{2} [ \d]\d \d{2}:\d{2}:\d{2} ([+-]\d{4} )?\d{4}\s*"
)
_SEPARATOR_START = b"From "

_ESCAPED_FROM = re.compile(rb">+From ")
_ESCAPE = b">"

_BLANK_LINES = (b"\n", b"\r\n")


@dataclass(frozen=True)
class RawMessage:
    """One email as stored."""

    data: bytes
    end: int  # Stream bytes consumed so far: progress.


def split_messages(stream: IO[bytes]) -> Iterator[RawMessage]:
    """Yield messages in order, holding one in memory at a time."""
    lines: list[bytes] = []
    position = 0
    after_blank = True  # File start counts as a blank line.
    in_message = False

    for line in stream:
        if after_blank and line.startswith(_SEPARATOR_START) and _SEPARATOR.fullmatch(line):
            if in_message:
                yield RawMessage(_join(lines), position)

            lines = []
            in_message = True
            after_blank = False
            position += len(line)
            continue

        position += len(line)
        after_blank = line in _BLANK_LINES

        # Text before the first separator belongs to no message.
        if not in_message:
            continue

        if line.startswith(_ESCAPE) and _ESCAPED_FROM.match(line):
            line = line[len(_ESCAPE):]
        lines.append(line)

    if in_message:
        yield RawMessage(_join(lines), position)


def _join(lines: list[bytes]) -> bytes:
    """Drop the blank line that precedes the next separator."""
    if lines and lines[-1] in _BLANK_LINES:
        lines.pop()

    return b"".join(lines)
