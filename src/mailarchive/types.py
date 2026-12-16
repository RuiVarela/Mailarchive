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
    skipped: int
    eta_seconds: Optional[int]
    error: Optional[str]


class UserStateDict(TypedDict):
    """Response of GET /api/me."""

    user: str
    has_index: bool
    source_changed: bool
