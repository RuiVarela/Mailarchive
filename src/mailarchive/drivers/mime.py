"""Parse one raw email into plain data."""
import csv
import hashlib
import html as html_lib
import mimetypes
import re
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from email import message_from_bytes
from email.errors import MessageError
from email.message import Message
from email.policy import Compat32
from email.utils import getaddresses, parsedate_to_datetime
from typing import Optional

from mailarchive.drivers.text import decode_bytes, decode_text, html_to_text

_PLAIN = "text/plain"
_HTML = "text/html"
_EMBEDDED_MAIL = "message/rfc822"
_ALTERNATIVE = "multipart/alternative"
_ATTACHMENT = "attachment"

_MESSAGE_ID = re.compile(r"<\s*([^<>\s]+)\s*>")
_UNSAFE_NAME_CHARS = re.compile(r"[\x00-\x1f\x7f]")
_PATH_SEPARATORS = re.compile(r"[/\\]")

_HEADERS_END = re.compile(rb"\n(?=\r?\n)")  # Before the blank line.

# With its folded lines, which start with a space or tab.
_LABELS_HEADER = re.compile(rb"^X-Gmail-Labels:.*(?:\n[ \t].*)*\n?", re.IGNORECASE | re.MULTILINE)


@dataclass(frozen=True)
class Address:
    """"Ana <ana@x.com>" → name, email."""

    name: str
    email: str


@dataclass(frozen=True)
class Attachment:
    """Any part that is not the body."""

    name: str
    content_type: str
    data: bytes
    content_id: Optional[str]
    is_inline: bool  # Image shown by the HTML body through "cid:".


@dataclass(frozen=True)
class Mail:
    """Everything the app needs from one email."""

    message_id: Optional[str]
    gmail_thread: Optional[str]
    references: tuple[str, ...]  # Oldest first.
    labels: tuple[str, ...]
    date: Optional[int]  # Unix seconds.
    senders: tuple[Address, ...]
    recipients: tuple[Address, ...]  # To, Cc, Bcc.
    to: tuple[Address, ...]
    cc: tuple[Address, ...]
    bcc: tuple[Address, ...]
    subject: str
    text: str  # Derived from HTML when there is no plain part.
    html: Optional[str]
    attachments: tuple[Attachment, ...]


@dataclass(frozen=True)
class _Body:
    text: Optional[str] = None
    html: Optional[str] = None


class _LenientPolicy(Compat32):
    """Serialize emails with broken headers instead of refusing."""

    verify_generated_headers = False


_LENIENT = _LenientPolicy()


class _RawPolicy(Compat32):
    """Keep raw 8-bit bytes in headers. The default turns them into "�"."""

    def header_fetch_parse(self, name: str, value: str) -> str:
        return value


_RAW = _RawPolicy()

# Where a file name may be, best first.
_NAME_PARAMS = {"content-disposition": "filename", "content-type": "name"}

# Raw headers: lowercase name → values, in order.
_Headers = dict[str, list[str]]


def parse_mail(raw: bytes) -> Mail:
    """Tolerates malformed headers, charsets and structure."""
    message = message_from_bytes(raw)
    headers = _read_headers(message)

    attachments: list[Attachment] = []
    body = _read_part(message, attachments)

    return Mail(
        message_id=_first_id(headers, "message-id"),
        gmail_thread=_first(headers, "x-gm-thrid") or None,
        references=_references(headers),
        labels=_labels(headers),
        date=_date(headers),
        senders=_addresses(headers, "from"),
        recipients=_addresses(headers, "to", "cc", "bcc"),
        to=_addresses(headers, "to"),
        cc=_addresses(headers, "cc"),
        bcc=_addresses(headers, "bcc"),
        subject=_first(headers, "subject"),
        text=_plain_text(body),
        html=body.html,
        attachments=tuple(_mark_inline(item, body.html) for item in attachments),
    )


def content_hash(raw: bytes) -> str:
    """Equal for the same email, ignoring Gmail labels: they change between Takeouts."""
    return hashlib.sha256(_without_labels(raw)).hexdigest()


# --- Headers ---


def _without_labels(raw: bytes) -> bytes:
    end = _HEADERS_END.search(raw)
    split = end.end() if end else len(raw)

    # Headers only: the body may quote the same line.
    return _LABELS_HEADER.sub(b"", raw[:split]) + raw[split:]


def _read_headers(message: Message) -> _Headers:
    headers: _Headers = {}
    for name, value in message.raw_items():
        headers.setdefault(name.lower(), []).append(str(value))
    return headers


def _first(headers: _Headers, name: str) -> str:
    return decode_text(headers.get(name, [""])[0])


def _first_id(headers: _Headers, name: str) -> Optional[str]:
    """"<a@b>" → "a@b"; accepts ids without brackets."""
    value = _first(headers, name)
    match = _MESSAGE_ID.search(value)
    return match.group(1) if match else value or None


def _references(headers: _Headers) -> tuple[str, ...]:
    found = _MESSAGE_ID.findall(_first(headers, "references"))
    return tuple(found or _MESSAGE_ID.findall(_first(headers, "in-reply-to")))


def _labels(headers: _Headers) -> tuple[str, ...]:
    """'Inbox,"a, b"' → Inbox | a, b"""
    rows = csv.reader([_first(headers, "x-gmail-labels")], skipinitialspace=True)
    names = (name.strip() for row in rows for name in row)

    # dict: unique, order kept.
    return tuple(dict.fromkeys(name for name in names if name))


def _date(headers: _Headers) -> Optional[int]:
    """Date header, else the newest Received stamp ("…; <date>")."""
    received = [value.rpartition(";")[2] for value in headers.get("received", [])]

    for value in headers.get("date", []) + received:
        try:
            parsed = parsedate_to_datetime(decode_text(value))
            return _timestamp(parsed)
        except (ValueError, TypeError, OverflowError, IndexError):
            continue

    return None


def _timestamp(value: datetime) -> int:
    # Naive means "-0000": UTC, not the server's zone.
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return int(value.timestamp())


def _addresses(headers: _Headers, *names: str) -> tuple[Address, ...]:
    result: list[Address] = []

    for value in (value for name in names for value in headers.get(name, [])):
        # Split before decoding: an encoded name may contain a comma.
        pairs = [pair for pair in getaddresses([value]) if pair[1]]

        if pairs:
            result += [Address(decode_text(name), decode_text(email)) for name, email in pairs]
            continue

        # Unparseable: keep it readable and searchable.
        text = decode_text(value)
        if text:
            result.append(Address(text, ""))

    return tuple(result)


# --- Body and attachments ---


def _read_part(part: Message, attachments: list[Attachment]) -> _Body:
    """Return the part's body; append its attachments."""
    content_type = part.get_content_type()

    # Forwarded mails and bounce reports: keep whole, do not merge into the body.
    if part.get_content_maintype() == "message":
        attachments.append(_attachment(part, content_type, _embedded_bytes(part)))
        return _Body()

    if part.is_multipart():
        bodies = [_read_part(child, attachments) for child in _children(part)]
        return _pick(bodies) if content_type == _ALTERNATIVE else _merge(bodies)

    payload = part.get_payload(decode=True)
    data = payload if isinstance(payload, bytes) else b""

    if not _is_body(part, content_type):
        attachments.append(_attachment(part, content_type, data))
        return _Body()

    text = decode_bytes(data, part.get_content_charset())
    return _Body(html=text) if content_type == _HTML else _Body(text=text)


def _children(part: Message) -> list[Message]:
    payload = part.get_payload()
    if not isinstance(payload, list):
        return []
    return [child for child in payload if isinstance(child, Message)]


def _is_body(part: Message, content_type: str) -> bool:
    # "multipart/*" without parts is malformed: show it as text.
    is_text = content_type in (_PLAIN, _HTML) or part.get_content_maintype() == "multipart"

    return is_text and part.get_content_disposition() != _ATTACHMENT and not part.get_filename()


def _pick(bodies: list[_Body]) -> _Body:
    """Alternatives: same content, several formats."""
    texts = [body.text for body in bodies if body.text and body.text.strip()]
    htmls = [body.html for body in bodies if body.html and body.html.strip()]

    return _Body(texts[0] if texts else None, htmls[-1] if htmls else None)


def _merge(bodies: list[_Body]) -> _Body:
    """Sequence: text, image, text… Keep every piece."""
    filled = [body for body in bodies if body.text or body.html]
    if len(filled) <= 1:
        return filled[0] if filled else _Body()

    text = "\n".join(_plain_text(body) for body in filled)
    if all(body.html is None for body in filled):
        return _Body(text=text)

    return _Body(text, "\n".join(body.html or _text_to_html(body.text) for body in filled))


def _plain_text(body: _Body) -> str:
    if body.text is not None:
        return body.text
    return html_to_text(body.html or "")


def _text_to_html(text: Optional[str]) -> str:
    return f"<pre>{html_lib.escape(text or '')}</pre>"


def _embedded_bytes(part: Message) -> bytes:
    """Serialize an embedded email; empty if it is too broken."""
    try:
        return b"\n".join(child.as_bytes(policy=_LENIENT) for child in _children(part))
    except (MessageError, ValueError, LookupError, TypeError, AttributeError):
        return b""


def _attachment(part: Message, content_type: str, data: bytes) -> Attachment:
    content_id = decode_text(str(part.get("Content-ID", ""))).strip("<> ")

    return Attachment(
        name=_file_name(part, content_type),
        content_type=content_type,
        data=data,
        content_id=content_id or None,
        is_inline=False,
    )


def _file_name(part: Message, content_type: str) -> str:
    """Base name only: "../../x.pdf" → "x.pdf"."""
    name = _UNSAFE_NAME_CHARS.sub("", _declared_name(part))
    name = _PATH_SEPARATORS.split(name)[-1].strip()

    if name.strip("."):
        return name

    extension = ".eml" if content_type == _EMBEDDED_MAIL else mimetypes.guess_extension(content_type)
    return f"{_ATTACHMENT}{extension or '.bin'}"


def _declared_name(part: Message) -> str:
    """Name from the headers. Some senders write "março.pdf" unencoded."""
    headers = Message(policy=_RAW)
    for header, content in part.raw_items():
        if header.lower() in _NAME_PARAMS:
            headers.set_raw(header, content)

    for header, param in _NAME_PARAMS.items():
        value = headers.get_param(param, header=header)

        # filename*=utf-8''mar%C3%A7o.pdf: one character per byte.
        if isinstance(value, tuple):
            charset, _, text = value
            return decode_bytes(text.encode("latin-1", "surrogateescape"), charset)
        if value:
            return decode_text(value)

    return ""


def _mark_inline(item: Attachment, html: Optional[str]) -> Attachment:
    if not item.content_id or not html or f"cid:{item.content_id}" not in html:
        return item
    return replace(item, is_inline=True)
