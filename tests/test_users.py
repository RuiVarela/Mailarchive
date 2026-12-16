"""Header → user and folders."""
from pathlib import Path
from typing import Any

import pytest

from mailarchive.config import Config
from mailarchive.services.users import (
    InvalidUserError,
    MissingUserError,
    UnknownUserError,
    resolve_user,
)
from tests.conftest import DEFAULT_USER

Settings = dict[str, Any]


@pytest.mark.parametrize(
    ("value", "user"),
    [("ana", "ana"), (" Ana ", "ana"), ("Bob@Example.com", "bob@example.com")],
)
def test_header_user(
    header_settings: Settings, source_root: Path, tmp_path: Path, value: str, user: str
) -> None:
    context = resolve_user(Config(**header_settings), [value])

    assert context.user == user
    assert context.source_dir == source_root / user
    assert context.data_dir == tmp_path / "data" / user


@pytest.mark.parametrize(
    "value", ["", ".", "..", "../ana", "ana/../me", "/etc", "a\\b", "a\x00b", "ana\nx", "{user}", "é"]
)
def test_unsafe_name(header_settings: Settings, default_settings: Settings, value: str) -> None:
    """Rejected even with a default: never falls back."""
    with pytest.raises(InvalidUserError):
        resolve_user(Config(**header_settings, **default_settings), [value])


def test_unknown_user(header_settings: Settings, default_settings: Settings) -> None:
    with pytest.raises(UnknownUserError):
        resolve_user(Config(**header_settings, **default_settings), ["eve"])


def test_duplicate_headers(header_settings: Settings) -> None:
    with pytest.raises(InvalidUserError):
        resolve_user(Config(**header_settings), ["ana", "bob@example.com"])


def test_no_header(header_settings: Settings, default_settings: Settings) -> None:
    context = resolve_user(Config(**header_settings, **default_settings), [])
    assert context.user == DEFAULT_USER
    assert context.source_dir == Path(default_settings["default_source_dir"])

    with pytest.raises(MissingUserError):
        resolve_user(Config(**header_settings), [])
