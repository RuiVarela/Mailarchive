"""Read-only access to source folders."""
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from mailarchive.drivers.archive import (
    MBOX_SUFFIX,
    ZIP_SUFFIX,
    ArchiveError,
    MboxEntry,
    list_mboxes,
    open_mbox,
)
from mailarchive.drivers.mbox import RawMessage, split_messages

_MAIL_SUFFIXES = frozenset({MBOX_SUFFIX, ZIP_SUFFIX})

# Likely Takeouts in a format we cannot read. ".gz" covers ".tar.gz".
_UNSUPPORTED_SUFFIXES = frozenset({".tgz", ".gz"})


class SourceError(Exception):
    """Source files are missing or unreadable. Message is safe to show."""


@dataclass(frozen=True)
class SourceStamp:
    """Identifies one version of a file: a change means a new Takeout."""

    name: str  # Relative to the source folder.
    size: int
    mtime: int  # Nanoseconds.


def source_exists(source_dir: Path) -> bool:
    """True if the user's source folder is there."""
    return source_dir.is_dir()


def list_stamps(source_dir: Path) -> list[SourceStamp]:
    """Every .zip and .mbox, newest first. Skips hidden files and symlinks."""
    stamps: list[SourceStamp] = []

    for path in _find_files(source_dir, _MAIL_SUFFIXES):
        stat = path.stat()
        name = path.relative_to(source_dir).as_posix()
        stamps.append(SourceStamp(name, stat.st_size, stat.st_mtime_ns))

    return sorted(stamps, key=lambda stamp: (-stamp.mtime, stamp.name))


def list_unsupported(source_dir: Path) -> list[str]:
    """Names of archives that will not be read, e.g. "takeout.tgz"."""
    paths = _find_files(source_dir, _UNSUPPORTED_SUFFIXES)
    return sorted(path.relative_to(source_dir).as_posix() for path in paths)


def list_mailboxes(source_dir: Path, stamps: list[SourceStamp]) -> list[MboxEntry]:
    """Mboxes inside the given files, same order."""
    try:
        return [entry for stamp in stamps for entry in list_mboxes(source_dir / stamp.name)]
    except ArchiveError as e:
        raise SourceError(str(e)) from e


def list_without_mbox(
    source_dir: Path, stamps: list[SourceStamp], mailboxes: list[MboxEntry]
) -> list[str]:
    """Names of files holding no mbox, e.g. a Takeout of photos."""
    used = {mailbox.path for mailbox in mailboxes}
    return [stamp.name for stamp in stamps if source_dir / stamp.name not in used]


def read_messages(mailbox: MboxEntry) -> Iterator[RawMessage]:
    """Stream the raw emails of one mbox."""
    try:
        with open_mbox(mailbox) as stream:
            yield from split_messages(stream)
    except ArchiveError as e:
        raise SourceError(str(e)) from e


def _find_files(source_dir: Path, suffixes: frozenset[str]) -> Iterator[Path]:
    """Files with these suffixes. Skips hidden files and symlinks."""
    for path in source_dir.rglob("*"):
        if path.suffix.lower() not in suffixes:
            continue
        if any(part.startswith(".") for part in path.relative_to(source_dir).parts):
            continue
        if path.is_symlink() or not path.is_file():
            continue

        yield path
