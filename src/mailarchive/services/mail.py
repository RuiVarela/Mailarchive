"""Read mail: labels, conversations, HTML, attachments."""
import base64
import re
from dataclasses import replace
from typing import Optional

from mailarchive.drivers.quote import reply_html, reply_text
from mailarchive.services.search import parse_query
from mailarchive.storage.index_reader import (
    Attachment,
    IndexReader,
    Mail,
    MessageRow,
    ThreadPosition,
    ThreadRow,
)
from mailarchive.storage.index_reader import NoIndexError as NoIndexError
from mailarchive.types import (
    HtmlView,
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

# "Fwd: x", "Enc: x": the original is the point, so it stays.
_FORWARD = re.compile(r"\s*(?:fwd?|enc|tr|wg|rv)\s*:", re.IGNORECASE)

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


def get_html(user: UserContext, key: str, view: HtmlView) -> str:
    """Untrusted HTML: serve only under a strict CSP. Raises NotFoundError."""
    mail = _read_mail(user, key)
    if not mail.html:
        raise NotFoundError("Email has no HTML")

    html = _reply_html(mail) if view == HtmlView.REPLY else None
    return _HTML_START + _embed_images(html or mail.html, mail.attachments)


def get_attachment(user: UserContext, key: str, number: int) -> Attachment:
    """Attachment by position. Raises NotFoundError."""
    attachments = _read_mail(user, key).attachments
    if not 0 <= number < len(attachments):
        raise NotFoundError("Unknown attachment")

    return attachments[number]


def _label_kind(name: str) -> LabelKind:
    is_system = name in _SYSTEM_LABELS or name.startswith(_CATEGORY_PREFIX)
    return LabelKind.SYSTEM if is_system else LabelKind.USER


def _label_rank(name: str) -> int:
    """Inbox 0, Starred 1… then categories, then user labels."""
    if name in _SYSTEM_LABELS:
        return _SYSTEM_LABELS.index(name)
    return len(_SYSTEM_LABELS) + (_label_kind(name) == LabelKind.USER)


def _read_mail(user: UserContext, key: str) -> Mail:
    with IndexReader(user.data_dir) as reader:
        mail = reader.mail(key)

    if mail is None:
        raise NotFoundError("Unknown email")
    return mail


def _embed_images(html: str, attachments: tuple[Attachment, ...]) -> str:
    """"cid:logo" → "data:image/png;base64,…"."""
    images = {item.content_id: item for item in attachments if item.is_inline and item.content_id}
    if not images:
        return html

    # Longest first: "cid:img1" is also the start of "cid:img10".
    ids = sorted(images, key=len, reverse=True)
    pattern = re.compile(f"cid:({'|'.join(re.escape(id_) for id_ in ids)})")
    return pattern.sub(lambda match: _data_uri(images[match[1]]), html)


def _data_uri(item: Attachment) -> str:
    return f"data:{item.content_type};base64,{base64.b64encode(item.data).decode()}"


def _reply_html(mail: Mail) -> Optional[str]:
    """None for forwards, and when there is no quote."""
    if not mail.html or _FORWARD.match(mail.subject):
        return None
    return reply_html(mail.html)


def _reply_text(mail: Mail) -> Optional[str]:
    if _FORWARD.match(mail.subject):
        return None
    return reply_text(mail.text)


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
    reply = _reply_text(row.mail)
    has_quote = _reply_html(row.mail) is not None if row.mail.html else reply is not None

    return {
        "key": row.key,
        "date": row.date,
        "sender": row.sender,
        "recipients": row.recipients,
        "subject": row.subject,
        "labels": list(row.labels),
        "text": row.mail.text,
        "reply_text": reply or row.mail.text,
        "has_html": bool(row.mail.html),
        "has_quote": has_quote,
        "attachments": [
            {
                "name": item.name,
                "content_type": item.content_type,
                "size": len(item.data),
                "is_inline": item.is_inline,
            }
            for item in row.mail.attachments
        ],
    }


def _format_cursor(position: ThreadPosition) -> str:
    return f"{position.last_date}_{position.id}"


def _parse_cursor(cursor: str) -> ThreadPosition:
    match = _CURSOR.fullmatch(cursor)
    if match is None:
        raise InvalidCursorError("Invalid cursor")
    return ThreadPosition(int(match[1]), int(match[2]))
