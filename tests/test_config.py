"""Config loading and validation."""
import json
from pathlib import Path
from typing import Any

import pytest

from mailarchive.config import Config, load_config

Settings = dict[str, Any]


def test_each_group_is_enough(header_settings: Settings, default_settings: Settings) -> None:
    assert Config(**header_settings).default_user is None
    assert Config(**default_settings).user_header is None
    Config(**header_settings, **default_settings)


def test_no_group_fails() -> None:
    with pytest.raises(ValueError, match="user_header"):
        Config()


@pytest.mark.parametrize("missing", ["user_header", "source_pattern", "data_pattern"])
def test_partial_header_group_fails(header_settings: Settings, missing: str) -> None:
    del header_settings[missing]
    with pytest.raises(ValueError, match=missing):
        Config(**header_settings)


@pytest.mark.parametrize("missing", ["default_user", "default_source_dir", "default_data_dir"])
def test_partial_default_group_fails(
    header_settings: Settings, default_settings: Settings, missing: str
) -> None:
    del default_settings[missing]
    with pytest.raises(ValueError, match=missing):
        Config(**header_settings, **default_settings)


@pytest.mark.parametrize("name", ["source_pattern", "data_pattern"])
def test_pattern_needs_placeholder(header_settings: Settings, name: str) -> None:
    header_settings[name] = "/shared"
    with pytest.raises(ValueError, match=name):
        Config(**header_settings)


def test_missing_default_source_fails(default_settings: Settings, tmp_path: Path) -> None:
    default_settings["default_source_dir"] = tmp_path / "nope"
    with pytest.raises(ValueError, match="not a directory"):
        Config(**default_settings)


def test_unknown_key_fails(default_settings: Settings) -> None:
    with pytest.raises(ValueError, match="user_heder"):
        Config(**{**default_settings, "user_heder": "X-Forwarded-User"})


def test_ignored_labels(default_settings: Settings) -> None:
    assert Config(**default_settings).ignored_labels == []
    assert Config(**default_settings, ignored_labels=["Chat"]).ignored_labels == ["Chat"]
    with pytest.raises(ValueError, match="ignored_labels"):
        Config(**{**default_settings, "ignored_labels": "Chat"})


def test_stripped_labels(default_settings: Settings) -> None:
    assert Config(**default_settings).stripped_labels == []
    assert Config(**default_settings, stripped_labels=["Opened"]).stripped_labels == ["Opened"]
    with pytest.raises(ValueError, match="stripped_labels"):
        Config(**{**default_settings, "stripped_labels": "Opened"})


def test_load_from_env(
    default_settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "custom.json"
    path.write_text(json.dumps({**default_settings, "port": 9000}))
    monkeypatch.setenv("MAILARCHIVE_CONFIG", str(path))

    assert load_config().port == 9000


def test_load_errors(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        load_config(tmp_path / "nope.json")

    broken = tmp_path / "broken.json"
    broken.write_text("{")
    with pytest.raises(ValueError, match="Invalid JSON"):
        load_config(broken)
