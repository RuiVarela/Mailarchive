"""Shared fixtures."""
from pathlib import Path
from typing import Any

import pytest

HEADER = "Remote-User"
DEFAULT_USER = "me"


@pytest.fixture
def source_root(tmp_path: Path) -> Path:
    """Source folders for ana, an email user, and the default user."""
    root = tmp_path / "source"
    for name in ("ana", "bob@example.com", DEFAULT_USER):
        (root / name).mkdir(parents=True)
    return root


@pytest.fixture
def header_settings(tmp_path: Path, source_root: Path) -> dict[str, Any]:
    """Header group only."""
    return {
        "user_header": HEADER,
        "source_pattern": f"{source_root}/{{user}}",
        "data_pattern": f"{tmp_path}/data/{{user}}",
    }


@pytest.fixture
def default_settings(tmp_path: Path, source_root: Path) -> dict[str, Any]:
    """Default group only."""
    return {
        "default_user": DEFAULT_USER,
        "default_source_dir": str(source_root / DEFAULT_USER),
        "default_data_dir": str(tmp_path / "data" / DEFAULT_USER),
    }
