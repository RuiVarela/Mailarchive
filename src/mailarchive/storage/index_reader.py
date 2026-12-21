"""Read a finished index."""
import logging
import sqlite3
import unicodedata
import zlib
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from types import TracebackType
from typing import Any, Optional, Self

# "as": services get these types from here, not from the driver.
from mailarchive.drivers.mime import Attachment as Attachment
from mailarchive.storage import schema
from mailarchive.storage.source import SourceStamp
from mailarchive.types import ContentType, MailFilter, MatchKind, Term

_logger = logging.getLogger(__name__)

_SNIPPET_WORDS = 24
_SNIPPET_CHARS = 200


class NoIndexError(Exception):
    """Nothing ingested yet, or the index must be rebuilt."""


@dataclass(frozen=True)
class ThreadPosition:
    """Place in the conversation list, which is sorted by these."""

    last_date: int
    id: int


@dataclass(frozen=True)
class ThreadRow:
    """One conversation."""

    position: ThreadPosition
    key: str
    subject: str
    count: int
    senders: tuple[str, ...]  # Unique, oldest first.
    has_attachment: bool
    snippet: str


@dataclass(frozen=True)
class AttachmentInfo:
    """An attachment, without its data."""

    name: str
    content_type: str
    size: int
    is_inline: bool


@dataclass(frozen=True)
class Body:
    """What the conversation view shows of one email."""

    to: str  # "Ana <ana@x.com>, bob@x.com"
    cc: str
    bcc: str
    preview: str  # Start of the reply.
    content_type: ContentType
    has_quote: bool
    attachments: tuple[AttachmentInfo, ...]  # By number.


@dataclass(frozen=True)
class Content:
    """An email's HTML or text, and the images HTML shows through "cid:"."""

    content: str
    cut: Optional[int]  # Where the quoted original starts; None: no quote.
    images: tuple[Attachment, ...]


@dataclass(frozen=True)
class MessageRow:
    """One email, with its content."""

    key: str
    date: Optional[int]
    sender: str
    recipients: str
    subject: str
    labels: tuple[str, ...]
    body: Body


def load_stamps(data_dir: Path) -> Optional[list[SourceStamp]]:
    """Files the index was built from; None without a usable index."""
    path = schema.index_path(data_dir)
    if not path.is_file():
        return None

    try:
        with closing(_connect(path)) as db:
            [version] = db.execute("PRAGMA user_version").fetchone()
            if version != schema.SCHEMA_VERSION:
                return None

            rows = db.execute("SELECT name, size, mtime FROM sources").fetchall()
    except sqlite3.DatabaseError:
        _logger.exception("Unreadable index: %s", path)
        return None

    return [SourceStamp(*row) for row in rows]


class IndexReader:
    """Use as a context manager, on one thread. Raises NoIndexError."""

    def __init__(self, data_dir: Path) -> None:
        # Also rejects damaged files and other schema versions.
        if load_stamps(data_dir) is None:
            raise NoIndexError("No index yet")

        self._db = _connect(schema.index_path(data_dir))
        self._db.create_function("fold", 1, _fold, deterministic=True)

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        kind: Optional[type[BaseException]],
        error: Optional[BaseException],
        trace: Optional[TracebackType],
    ) -> None:
        self._db.close()

    def labels(self) -> list[tuple[str, int]]:
        """Names and conversation counts."""
        return self._db.execute(
            "SELECT l.name, count(DISTINCT m.thread_id) FROM labels l"
            " JOIN message_labels ON label_id = l.id JOIN messages m ON m.id = message_id"
            " GROUP BY l.id ORDER BY fold(l.name)"
        ).fetchall()

    def threads(
        self, mail_filter: MailFilter, after: Optional[ThreadPosition], limit: int
    ) -> list[ThreadRow]:
        """Conversations with a matching email, newest first."""
        conditions: list[str] = []
        params: list[Any] = []

        # Skipped without a filter: browsing then only walks an index.
        if mail_filter != MailFilter():
            query = _Query(mail_filter)
            conditions.append(f"id IN (SELECT m.thread_id {query.sql})")
            params += query.params
        if after:
            conditions.append("(last_date, id) < (?, ?)")
            params += [after.last_date, after.id]

        where = f"WHERE {' AND '.join(conditions)}" if conditions else ""
        rows = self._db.execute(
            f"SELECT id, key, subject, last_date, count FROM threads {where}"
            " ORDER BY last_date DESC, id DESC LIMIT ?",
            (*params, limit),
        ).fetchall()

        ids = [row[0] for row in rows]
        senders, with_attachment = self._thread_details(ids)
        snippets = self._snippets(mail_filter, ids)

        return [
            ThreadRow(
                ThreadPosition(last_date, id_), key, subject, count,
                tuple(senders[id_]), id_ in with_attachment, snippets[id_],
            )
            for id_, key, subject, last_date, count in rows
        ]

    def thread(self, key: str) -> Optional[tuple[str, list[MessageRow]]]:
        """Subject and emails, oldest first; None if unknown."""
        found = self._db.execute("SELECT id, subject FROM threads WHERE key = ?", (key,)).fetchone()
        if found is None:
            return None

        thread_id, subject = found
        rows = self._db.execute(
            "SELECT m.id, m.key, m.date, m.sender, m.recipients, m.subject,"
            " b.to_people, b.cc_people, b.bcc_people,"
            " b.preview, b.content_type, b.cut IS NOT NULL"
            " FROM messages m JOIN bodies b ON b.message_id = m.id"
            " WHERE m.thread_id = ? ORDER BY m.date IS NULL, m.date, m.id",
            (thread_id,),
        ).fetchall()
        files = self._attachment_infos([row[0] for row in rows])

        return subject, [
            MessageRow(
                message_key, date, sender, recipients, title, self._message_labels(id_),
                Body(
                    to, cc, bcc, preview, ContentType(content_type), bool(has_quote),
                    tuple(files.get(id_, [])),
                ),
            )
            for (
                id_, message_key, date, sender, recipients, title,
                to, cc, bcc, preview, content_type, has_quote,
            ) in rows
        ]

    def content(self, key: str, content_type: ContentType) -> Optional[Content]:
        """One email's content; None if unknown or of another type."""
        found = self._db.execute(
            "SELECT id, content, cut FROM messages JOIN bodies ON id = message_id"
            " WHERE key = ? AND content_type = ?",
            (key, content_type),
        ).fetchone()
        if found is None:
            return None

        message_id, content, cut = found
        images = self._images(message_id) if content_type == ContentType.HTML else ()
        return Content(zlib.decompress(content).decode(), cut, images)

    def _images(self, message_id: int) -> tuple[Attachment, ...]:
        """Inline images that HTML shows through "cid:"."""
        rows = self._db.execute(
            "SELECT name, content_type, data, content_id FROM attachments"
            " WHERE message_id = ? AND is_inline AND content_id IS NOT NULL",
            (message_id,),
        )
        return tuple(
            Attachment(name, kind, data, content_id, True) for name, kind, data, content_id in rows
        )

    def attachment(self, key: str, number: int) -> Optional[Attachment]:
        """One attachment by position; None if unknown."""
        found = self._db.execute(
            "SELECT name, content_type, data, content_id, is_inline"
            " FROM attachments JOIN messages ON id = message_id"
            " WHERE key = ? AND number = ?",
            (key, number),
        ).fetchone()
        if found is None:
            return None

        name, kind, data, content_id, is_inline = found
        return Attachment(name, kind, data, content_id, bool(is_inline))

    def _attachment_infos(self, ids: list[int]) -> dict[int, list[AttachmentInfo]]:
        """Attachments by email, in order; data not loaded."""
        infos: dict[int, list[AttachmentInfo]] = {}
        rows = self._db.execute(
            "SELECT message_id, name, content_type, size, is_inline FROM attachments"
            f" WHERE message_id IN ({_marks(ids)}) ORDER BY message_id, number",
            ids,
        )
        for message_id, name, kind, size, is_inline in rows:
            info = AttachmentInfo(name, kind, size, bool(is_inline))
            infos.setdefault(message_id, []).append(info)
        return infos

    def _message_labels(self, message_id: int) -> tuple[str, ...]:
        rows = self._db.execute(
            "SELECT name FROM labels JOIN message_labels ON label_id = id"
            " WHERE message_id = ? ORDER BY fold(name)",
            (message_id,),
        )
        return tuple(name for [name] in rows)

    def _thread_details(self, ids: list[int]) -> tuple[dict[int, list[str]], set[int]]:
        """Senders by thread, and the threads with attachments."""
        senders: dict[int, list[str]] = {id_: [] for id_ in ids}
        with_attachment: set[int] = set()

        rows = self._db.execute(
            "SELECT thread_id, sender, has_attachment FROM messages"
            f" WHERE thread_id IN ({_marks(ids)}) ORDER BY date IS NULL, date, id",
            ids,
        )
        for thread_id, sender, has_attachment in rows:
            if sender and sender not in senders[thread_id]:
                senders[thread_id].append(sender)
            if has_attachment:
                with_attachment.add(thread_id)

        return senders, with_attachment

    def _snippets(self, mail_filter: MailFilter, ids: list[int]) -> dict[int, str]:
        """Text around the match, from each thread's newest matching email."""
        query = _Query(mail_filter)

        # SQLite takes m.id from the row holding the max().
        rows = self._db.execute(
            f"SELECT m.thread_id, m.id, max(coalesce(m.date, 0)) {query.sql}"
            f" AND m.thread_id IN ({_marks(ids)}) GROUP BY m.thread_id",
            (*query.params, *ids),
        ).fetchall()
        texts = self._message_snippets([id_ for _, id_, _ in rows], query.match)
        return {thread_id: texts[id_] for thread_id, id_, _ in rows}

    def _message_snippets(self, ids: list[int], match: str) -> dict[int, str]:
        if match:
            # -1: the column that matches best. "+rowid": match once and filter,
            # or SQLite would repeat the whole match for every id.
            rows = self._db.execute(
                "SELECT rowid, snippet(search, -1, '', '', '…', ?) FROM search"
                f" WHERE search MATCH ? AND +rowid IN ({_marks(ids)})",
                (_SNIPPET_WORDS, match, *ids),
            )
        else:
            rows = self._db.execute(
                f"SELECT rowid, substr(body, 1, ?) FROM search WHERE rowid IN ({_marks(ids)})",
                (_SNIPPET_CHARS, *ids),
            )

        return {id_: " ".join(text.split()) for id_, text in rows}


class _Query:
    """MailFilter as SQL: "FROM messages m … WHERE …", with its parameters."""

    def __init__(self, mail_filter: MailFilter) -> None:
        self.match = _fts_match(mail_filter)
        self.params: list[Any] = []

        tables = "messages m"
        self._conditions = ["TRUE"]

        if self.match:
            tables = "search JOIN messages m ON m.id = search.rowid"
            self._add("search MATCH ?", self.match)

        for sender in mail_filter.senders:
            self._add("instr(fold(m.sender), ?)", _fold(sender))
        for recipient in mail_filter.recipients:
            self._add("instr(fold(m.recipients), ?)", _fold(recipient))
        for label in mail_filter.labels:
            self._add(
                "m.id IN (SELECT message_id FROM message_labels JOIN labels l ON l.id = label_id"
                " WHERE fold(l.name) = ?)",
                _fold(label),
            )

        if mail_filter.after is not None:
            self._add("m.date >= ?", mail_filter.after)
        if mail_filter.before is not None:
            self._add("m.date < ?", mail_filter.before)
        if mail_filter.needs_attachment:
            self._conditions.append("m.has_attachment")

        self.sql = f"FROM {tables} WHERE {' AND '.join(self._conditions)}"

    def _add(self, condition: str, value: Any) -> None:
        self._conditions.append(condition)
        self.params.append(value)


def _fts_match(mail_filter: MailFilter) -> str:
    """'"annual report" AND "inv" * AND subject : "x"'; empty without text."""
    terms = [_fts_term(term) for term in mail_filter.terms]
    subjects = [f"subject : {_fts_term(term)}" for term in mail_filter.subjects]
    return " AND ".join(terms + subjects)


def _fts_term(term: Term) -> str:
    """Quoted: no user input is ever FTS5 syntax. FTS5 stops at a NUL."""
    text = term.text.replace("\x00", " ").replace('"', '""')
    return f'"{text}" *' if term.kind == MatchKind.PREFIX else f'"{text}"'


def _fold(text: str) -> str:
    """Drop case and accents: "José" → "jose"."""
    decomposed = unicodedata.normalize("NFKD", text.casefold())
    return "".join(char for char in decomposed if not unicodedata.combining(char))


def _marks(values: list[int]) -> str:
    """Placeholders: [7, 8] → ?,?"""
    return ",".join("?" * len(values))



def _connect(path: Path) -> sqlite3.Connection:
    return sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
