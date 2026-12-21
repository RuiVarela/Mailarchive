"""Build a new index beside the old one, then swap.

    index.db.tmp ─► add() × n ─► finish() ─► rename to index.db
                        └─ error: delete .tmp, index.db untouched
"""
import hashlib
import os
import sqlite3
import zlib
from collections.abc import Sequence
from enum import StrEnum
from pathlib import Path
from types import TracebackType
from typing import Optional, Self

from mailarchive.drivers.mime import Address, Mail, content_hash, parse_mail
from mailarchive.drivers.quote import html_cut, is_forward, text_cut
from mailarchive.storage import schema
from mailarchive.storage.source import SourceStamp
from mailarchive.types import ContentType

_TEMP_SUFFIX = ".tmp"

# 64-bit hex: short URLs, no realistic collisions.
_KEY_LENGTH = 16

# Longer texts are logs or dumps; keep the index small.
_MAX_BODY_CHARS = 1_000_000

# Collapsed email in a thread: one line.
PREVIEW_CHARS = 200


class BadMailError(Exception):
    """Email cannot be parsed."""


class AddResult(StrEnum):
    """Outcome of add()."""

    ADDED = "added"
    DUPLICATE = "duplicate"
    IGNORED = "ignored"  # Has an ignored label.
    CONFLICT = "conflict"  # Dropped as a duplicate, but the content differs.


class IndexWriter:
    """Use as a context manager, on one thread. Nothing is visible before finish()."""

    def __init__(
        self,
        data_dir: Path,
        ignored_labels: Sequence[str] = (),
        stripped_labels: Sequence[str] = (),
    ) -> None:
        self._ignored_labels = frozenset(name.casefold() for name in ignored_labels)
        self._stripped_labels = frozenset(name.casefold() for name in stripped_labels)
        self._ignored_keys: set[str] = set()
        self._path = schema.index_path(data_dir)
        self._temp = self._path.with_name(self._path.name + _TEMP_SUFFIX)

        # Name/key → row id; saves a query per email.
        self._thread_ids: dict[str, int] = {}
        self._label_ids: dict[str, int] = {}

        data_dir.mkdir(parents=True, exist_ok=True)
        self._temp.unlink(missing_ok=True)
        self._db = sqlite3.connect(self._temp, isolation_level=None)
        self._open()

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        kind: Optional[type[BaseException]],
        error: Optional[BaseException],
        trace: Optional[TracebackType],
    ) -> None:
        # No-op after finish().
        self._db.close()
        self._temp.unlink(missing_ok=True)

    def add(self, data: bytes) -> AddResult:
        """Store one raw email. Raises BadMailError."""
        try:
            mail = parse_mail(data)
        except Exception as e:
            raise BadMailError(str(e)) from e

        key = _hash(mail.message_id.encode() if mail.message_id else data)
        if self._is_ignored(mail, key):
            return AddResult.IGNORED

        sender = _people(mail.senders)
        recipients = _people(mail.recipients)
        files = [item.name for item in mail.attachments if not item.is_inline]

        digest = content_hash(data)

        cursor = self._db.execute(
            "INSERT OR IGNORE INTO messages"
            " (key, thread_id, date, sender, recipients, subject, has_attachment, content_hash)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                key, self._thread_id(_thread_key(mail, key)), mail.date,
                sender, recipients, mail.subject, bool(files), digest,
            ),
        )
        if cursor.rowcount == 0:
            return AddResult.DUPLICATE if self._is_stored(key, digest) else AddResult.CONFLICT

        message_id = cursor.lastrowid
        assert message_id is not None
        self._add_content(message_id, mail)
        self._db.execute(
            "INSERT INTO search (rowid, subject, people, body, attachment_names)"
            " VALUES (?, ?, ?, ?, ?)",
            (
                message_id, mail.subject, f"{sender}\n{recipients}",
                mail.text[:_MAX_BODY_CHARS], "\n".join(files),
            ),
        )
        # Stripped after the ignored check: "Trash" may be both.
        labels = [name for name in mail.labels if name.casefold() not in self._stripped_labels]
        self._db.executemany(
            "INSERT INTO message_labels (label_id, message_id) VALUES (?, ?)",
            [(self._label_id(name), message_id) for name in labels],
        )
        return AddResult.ADDED

    def finish(self, stamps: list[SourceStamp]) -> None:
        """Complete the index and replace the old one."""
        self._db.executemany(
            "INSERT INTO sources (name, size, mtime) VALUES (?, ?, ?)",
            [(stamp.name, stamp.size, stamp.mtime) for stamp in stamps],
        )
        self._db.execute(schema.OPTIMIZE_SEARCH)
        self._db.execute("COMMIT")

        self._db.executescript(schema.CREATE_INDEXES + schema.FILL_THREADS)
        self._db.execute(f"PRAGMA user_version = {schema.SCHEMA_VERSION}")
        self._db.close()

        # On disk before the rename, or a power cut could leave a broken index.
        with open(self._temp, "rb+") as f:
            os.fsync(f.fileno())
        self._temp.replace(self._path)

    def _open(self) -> None:
        # No crash safety needed: an unfinished file is thrown away.
        self._db.execute("PRAGMA journal_mode = OFF")
        self._db.execute("PRAGMA synchronous = OFF")
        self._db.executescript(schema.CREATE_TABLES)
        self._db.execute("BEGIN")

    def _is_ignored(self, mail: Mail, key: str) -> bool:
        """Remembers the email: an older copy may lack the label, e.g. before "Trash"."""
        if any(name.casefold() in self._ignored_labels for name in mail.labels):
            self._ignored_keys.add(key)

        return key in self._ignored_keys

    def _add_content(self, message_id: int, mail: Mail) -> None:
        """Body, quote cut and attachments: all that reading needs."""
        # Forwards keep their original: it is the point.
        cut = not is_forward(mail.subject)
        reply_cut = text_cut(mail.text) if cut else None

        # Reply only: "Thanks!", not "Thanks! On Mon, Ana wrote: …".
        preview = mail.text[:reply_cut].rstrip() if reply_cut else mail.text

        # HTML when there is any: the text is then only for search and preview.
        if mail.html:
            content_type, content = ContentType.HTML, mail.html
            content_cut = html_cut(mail.html) if cut else None
        else:
            content_type, content, content_cut = ContentType.TEXT, mail.text, reply_cut

        self._db.execute(
            "INSERT INTO bodies VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                message_id, _people(mail.to), _people(mail.cc), _people(mail.bcc),
                content_type, zlib.compress(content.encode()), content_cut,
                preview[:PREVIEW_CHARS],
            ),
        )
        self._db.executemany(
            "INSERT INTO attachments VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (
                    message_id, number, item.name, item.content_type, item.content_id,
                    item.is_inline, len(item.data), item.data,
                )
                for number, item in enumerate(mail.attachments)
            ],
        )

    def _is_stored(self, key: str, digest: str) -> bool:
        """True if the email kept under this key has the same content."""
        [kept] = self._db.execute(
            "SELECT content_hash FROM messages WHERE key = ?", (key,)
        ).fetchone()
        return bool(kept == digest)

    def _thread_id(self, key: str) -> int:
        return self._row_id(self._thread_ids, "INSERT INTO threads (key) VALUES (?)", key)

    def _label_id(self, name: str) -> int:
        return self._row_id(self._label_ids, "INSERT INTO labels (name) VALUES (?)", name)

    def _row_id(self, cache: dict[str, int], insert: str, value: str) -> int:
        if value not in cache:
            row_id = self._db.execute(insert, (value,)).lastrowid
            assert row_id is not None
            cache[value] = row_id
        return cache[value]


def _thread_key(mail: Mail, message_key: str) -> str:
    """Gmail's thread, else the first email of the reply chain, else itself."""
    if mail.gmail_thread:
        return _hash(f"gmail:{mail.gmail_thread}".encode())
    if mail.references:
        return _hash(mail.references[0].encode())
    return message_key


def _hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()[:_KEY_LENGTH]


def _people(addresses: tuple[Address, ...]) -> str:
    """Ana <ana@x.com>, bob@x.com"""
    return ", ".join(_person(address) for address in addresses)


def _person(address: Address) -> str:
    if address.name and address.email:
        return f"{address.name} <{address.email}>"
    return address.name or address.email
