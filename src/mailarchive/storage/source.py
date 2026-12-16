"""Read-only access to source folders."""
from pathlib import Path


def source_exists(source_dir: Path) -> bool:
    """True if the user's source folder is there."""
    return source_dir.is_dir()
