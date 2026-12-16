"""Shared types."""
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class UserContext:
    """Who is asking, and where their mail lives."""

    user: str
    source_dir: Path
    data_dir: Path
