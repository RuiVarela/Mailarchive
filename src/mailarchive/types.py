"""Shared types."""
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Optional, TypedDict


@dataclass(frozen=True)
class UserContext:
    """Who is asking, and where their mail lives."""

    user: str
    source_dir: Path
    data_dir: Path


class IngestStatus(StrEnum):
    """Ingestion job state."""

    IDLE = "idle"  # Never ran, or finished.
    QUEUED = "queued"  # Another user's job is running.
    RUNNING = "running"
    FAILED = "failed"


class IngestPhase(StrEnum):
    """What a running job is doing."""

    READING = "reading"
    FINALIZING = "finalizing"


class IngestProgressDict(TypedDict):
    """Ingestion status as sent to the browser."""

    status: IngestStatus
    phase: Optional[IngestPhase]
    done_bytes: int
    total_bytes: int
    messages: int
    duplicates: int
    skipped: int  # Unreadable.
    ignored: int  # With a label from the config's ignored_labels.
    eta_seconds: Optional[int]
    error: Optional[str]
    warnings: list[str]  # Files without emails, conflicting duplicates.


class UserStateDict(TypedDict):
    """Response of GET /api/me."""

    user: str
    has_index: bool
    source_changed: bool


class MatchKind(StrEnum):
    """How a search term matches."""

    WORDS = "words"  # Consecutive whole words.
    PREFIX = "prefix"  # Same, but the last word may continue: "inv*".


@dataclass(frozen=True)
class Term:
    """Text to look for."""

    text: str
    kind: MatchKind = MatchKind.WORDS


@dataclass(frozen=True)
class MailFilter:
    """Parsed search. An email must satisfy every condition."""

    terms: tuple[Term, ...] = ()  # Anywhere in the email.
    subjects: tuple[Term, ...] = ()
    senders: tuple[str, ...] = ()  # Part of a name or address.
    recipients: tuple[str, ...] = ()
    labels: tuple[str, ...] = ()  # Full names.
    after: Optional[int] = None  # Unix seconds, inclusive.
    before: Optional[int] = None  # Exclusive.
    needs_attachment: bool = False


class BodyView(StrEnum):
    """Part of an email's body to serve."""

    FULL = "full"
    REPLY = "reply"  # Without the quoted original.


class ContentType(StrEnum):
    """How an email's body is shown."""

    HTML = "html"  # GET /api/messages/{key}/html, in a sandboxed iframe.
    TEXT = "text"  # GET /api/messages/{key}/text.


class LabelKind(StrEnum):
    """Who made a label."""

    SYSTEM = "system"  # Gmail: Inbox, Sent, Category Updates…
    USER = "user"


class LabelDict(TypedDict):
    """One Gmail label."""

    name: str
    kind: LabelKind
    count: int  # Conversations.


class ThreadSummaryDict(TypedDict):
    """One line of the conversation list."""

    key: str
    subject: str
    date: Optional[int]  # Newest email.
    count: int
    senders: list[str]  # Oldest first.
    has_attachment: bool
    snippet: str


class ThreadPageDict(TypedDict):
    """Response of GET /api/threads."""

    threads: list[ThreadSummaryDict]
    next_cursor: Optional[str]  # None on the last page.


class AttachmentDict(TypedDict):
    """Attachment, without its data. Its position is its number in URLs."""

    name: str
    content_type: str
    size: int
    is_inline: bool  # Already shown in the HTML.


class MessageDict(TypedDict):
    """One email of a conversation."""

    key: str
    date: Optional[int]
    sender: str
    to: str  # "Ana <ana@x.com>, bob@x.com"
    cc: str
    bcc: str
    subject: str
    labels: list[str]
    preview: str  # Start of the reply. Bodies load on demand: threads stay small.
    content_type: ContentType
    has_quote: bool  # The body, HTML or text, has a quoted original to hide.
    attachments: list[AttachmentDict]


class ThreadDict(TypedDict):
    """Response of GET /api/threads/{key}."""

    key: str
    subject: str
    messages: list[MessageDict]  # Oldest first.
