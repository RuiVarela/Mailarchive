"""Read mail: labels, conversations, HTML, attachments."""
import base64
import re
from dataclasses import replace
from typing import Optional

from mailarchive.services.search import parse_query
from mailarchive.storage.index_reader import (
    Attachment,
    IndexReader,
    MessageRow,
    ThreadPosition,
    ThreadRow,
)
from mailarchive.storage.index_reader import NoIndexError as NoIndexError
from mailarchive.types import (
    BodyView,
    ContentType,
    LabelDict,
    LabelKind,
    MessageDict,
    ThreadDict,
    ThreadPageDict,
    ThreadSummaryDict,
    UserContext,
)

_PAGE_SIZE = 50

# Gmail's own labels, in display order. English only: Takeout uses the
# account's language, and in others they pass for user labels.
_SYSTEM_LABELS = (
    "Inbox", "Starred", "Important", "Sent", "Drafts", "Archived",
    "Chat", "Opened", "Unread", "Spam", "Trash",
)
_CATEGORY_PREFIX = "Category "  # "Category Updates"; after the others.

# "<last_date>_<id>" of the last conversation shown. Bounded: SQLite has 64-bit integers.
_CURSOR = re.compile(r"(-?[0-9]{1,18})_([0-9]{1,18})")

# Before the email's own styles, which win. Browsers default to Times.
_DEFAULT_FONT = (
    '<style>body { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI",'
    " Roboto, Helvetica, Arial, sans-serif; }</style>"
)

# Doctype first, or browsers use quirks mode. Links open in a new tab.
_HTML_START = '<!DOCTYPE html><base target="_blank">' + _DEFAULT_FONT


class NotFoundError(Exception):
    """No such conversation, email or attachment."""


class InvalidCursorError(Exception):
    """Cursor was not made by list_threads()."""


def list_labels(user: UserContext) -> list[LabelDict]:
    """Gmail's own labels, then the user's by name."""
    with IndexReader(user.data_dir) as reader:
        rows = reader.labels()

    # Stable sort: equal ranks stay sorted by name.
    rows.sort(key=lambda row: _label_rank(row[0]))
    return [{"name": name, "kind": _label_kind(name), "count": count} for name, count in rows]


def list_threads(
    user: UserContext, query: str, label: Optional[str], cursor: Optional[str]
) -> ThreadPageDict:
    """One page of conversations, newest first."""
    position = _parse_cursor(cursor) if cursor else None
    mail_filter = parse_query(query)
    if label:
        mail_filter = replace(mail_filter, labels=(*mail_filter.labels, label))

    # One extra row tells whether there is a next page.
    with IndexReader(user.data_dir) as reader:
        rows = reader.threads(mail_filter, position, _PAGE_SIZE + 1)

    page = rows[:_PAGE_SIZE]
    has_more = len(rows) > len(page)

    return {
        "threads": [_summary(row) for row in page],
        "next_cursor": _format_cursor(page[-1].position) if has_more else None,
    }


def get_thread(user: UserContext, key: str) -> ThreadDict:
    """A whole conversation. Raises NotFoundError."""
    with IndexReader(user.data_dir) as reader:
        found = reader.thread(key)

    if found is None:
        raise NotFoundError("Unknown conversation")

    subject, rows = found
    return {"key": key, "subject": subject, "messages": [_message(row) for row in rows]}


def get_text(user: UserContext, key: str, view: BodyView) -> str:
    """Plain text: show only as text. Raises NotFoundError."""
    with IndexReader(user.data_dir) as reader:
        body = reader.content(key, ContentType.TEXT)

    if body is None:
        raise NotFoundError("Unknown text email")
    return _reply(body.content, body.cut) if view == BodyView.REPLY else body.content


def get_html(user: UserContext, key: str, view: BodyView) -> str:
    """Untrusted HTML: serve only under a strict CSP. Raises NotFoundError."""
    with IndexReader(user.data_dir) as reader:
        body = reader.content(key, ContentType.HTML)

    if body is None:
        raise NotFoundError("Unknown HTML email")

    html = body.content[:body.cut] if view == BodyView.REPLY and body.cut else body.content
    return _HTML_START + _embed_images(html, body.images)


def get_attachment(user: UserContext, key: str, number: int) -> Attachment:
    """Attachment by position. Raises NotFoundError."""
    with IndexReader(user.data_dir) as reader:
        item = reader.attachment(key, number)

    if item is None:
        raise NotFoundError("Unknown attachment")
    return item


def _label_kind(name: str) -> LabelKind:
    is_system = name in _SYSTEM_LABELS or name.startswith(_CATEGORY_PREFIX)
    return LabelKind.SYSTEM if is_system else LabelKind.USER


def _label_rank(name: str) -> int:
    """Inbox 0, Starred 1… then categories, then user labels."""
    if name in _SYSTEM_LABELS:
        return _SYSTEM_LABELS.index(name)
    return len(_SYSTEM_LABELS) + (_label_kind(name) == LabelKind.USER)


def _embed_images(html: str, attachments: tuple[Attachment, ...]) -> str:
    """"cid:logo" → "data:image/png;base64,…"."""
    images = {item.content_id: item for item in attachments if item.content_id}
    if not images:
        return html

    # Longest first: "cid:img1" is also the start of "cid:img10".
    ids = sorted(images, key=len, reverse=True)
    pattern = re.compile(f"cid:({'|'.join(re.escape(id_) for id_ in ids)})")
    return pattern.sub(lambda match: _data_uri(images[match[1]]), html)


def _data_uri(item: Attachment) -> str:
    return f"data:{item.content_type};base64,{base64.b64encode(item.data).decode()}"


def _summary(row: ThreadRow) -> ThreadSummaryDict:
    return {
        "key": row.key,
        "subject": row.subject,
        "date": row.position.last_date or None,  # 0: unknown.
        "count": row.count,
        "senders": list(row.senders),
        "has_attachment": row.has_attachment,
        "snippet": row.snippet,
    }


def _message(row: MessageRow) -> MessageDict:
    body = row.body

    return {
        "key": row.key,
        "date": row.date,
        "sender": row.sender,
        "to": body.to,
        "cc": body.cc,
        "bcc": body.bcc,
        "subject": row.subject,
        "labels": list(row.labels),
        "preview": body.preview,
        "content_type": body.content_type,
        "has_quote": body.has_quote,
        "attachments": [
            {
                "name": item.name,
                "content_type": item.content_type,
                "size": item.size,
                "is_inline": item.is_inline,
            }
            for item in body.attachments
        ],
    }


def _reply(text: str, cut: Optional[int]) -> str:
    """Text without the quoted original."""
    return text[:cut].rstrip() if cut else text


def _format_cursor(position: ThreadPosition) -> str:
    return f"{position.last_date}_{position.id}"


def _parse_cursor(cursor: str) -> ThreadPosition:
    match = _CURSOR.fullmatch(cursor)
    if match is None:
        raise InvalidCursorError("Invalid cursor")
    return ThreadPosition(int(match[1]), int(match[2]))
