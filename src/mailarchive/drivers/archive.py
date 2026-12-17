"""Find and open mboxes, plain or inside a Takeout zip.

    All mail.mbox    ─► 1 entry
    takeout-001.zip  ─► 1 entry per *.mbox member
"""
import io
import zipfile
import zlib
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import IO, Optional

MBOX_SUFFIX = ".mbox"
ZIP_SUFFIX = ".zip"

_BUFFER_BYTES = 1024 * 1024

# Finder adds junk copies under this folder.
_MACOS_JUNK = "__MACOSX"


class ArchiveError(Exception):
    """File is corrupt, encrypted or unsupported."""


@dataclass(frozen=True)
class MboxEntry:
    """One readable mbox."""

    path: Path
    member: Optional[str]  # Name inside the zip; None for a plain file.
    size: int  # Uncompressed bytes: progress total.

    @property
    def label(self) -> str:
        """For messages: "takeout.zip/Takeout/Mail/All.mbox"."""
        return f"{self.path.name}/{self.member}" if self.member else self.path.name


def list_mboxes(path: Path) -> list[MboxEntry]:
    """Mboxes in one file; empty for other file types."""
    suffix = path.suffix.lower()

    if suffix == MBOX_SUFFIX:
        return [MboxEntry(path, None, path.stat().st_size)]

    if suffix != ZIP_SUFFIX:
        return []

    try:
        with zipfile.ZipFile(path) as zf:
            infos = zf.infolist()
    except zipfile.BadZipFile as e:
        raise ArchiveError(f"{path.name}: {e}") from e

    return [
        MboxEntry(path, info.filename, info.file_size)
        for info in infos
        if _is_mbox_member(info)
    ]


@contextmanager
def open_mbox(entry: MboxEntry) -> Iterator[IO[bytes]]:
    """Stream an mbox from its start. Raises ArchiveError, also while reading."""
    if entry.member is None:
        with open(entry.path, "rb", buffering=_BUFFER_BYTES) as f:
            yield f
        return

    try:
        with zipfile.ZipFile(entry.path) as zf, _open_member(zf, entry.member) as f:
            # ZipExtFile.readline is slow; BufferedReader's is not.
            yield io.BufferedReader(f, _BUFFER_BYTES)
    except (zipfile.BadZipFile, zlib.error, EOFError) as e:
        raise ArchiveError(f"{entry.path.name}: {e}") from e


def _open_member(zf: zipfile.ZipFile, member: str) -> zipfile.ZipExtFile:
    try:
        stream = zf.open(member)
    except (RuntimeError, NotImplementedError) as e:
        # RuntimeError: encrypted. NotImplementedError: unknown compression.
        raise ArchiveError(f"{member}: {e}") from e

    assert isinstance(stream, zipfile.ZipExtFile)
    return stream


def _is_mbox_member(info: zipfile.ZipInfo) -> bool:
    path = PurePosixPath(info.filename)

    if info.is_dir() or path.suffix.lower() != MBOX_SUFFIX:
        return False

    return _MACOS_JUNK not in path.parts and not path.name.startswith(".")
