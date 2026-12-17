"""The frontend is served, and ships in the wheel."""
import shutil
import subprocess
import sys
import zipfile
from http import HTTPStatus
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from mailarchive.app import create_app
from mailarchive.config import Config

_ROOT = Path(__file__).parent.parent
_PACKAGE = _ROOT / "src" / "mailarchive"


@pytest.mark.parametrize(
    ("path", "content_type"),
    [("/", "text/html"), ("/js/main.js", "javascript"), ("/css/base.css", "text/css")],
)
def test_files_served(default_settings: dict[str, Any], path: str, content_type: str) -> None:
    response = TestClient(create_app(Config(**default_settings))).get(path)

    assert response.status_code == HTTPStatus.OK
    assert content_type in response.headers["Content-Type"]
    assert response.headers["Cache-Control"] == "no-cache"
    assert "default-src 'self'" in response.headers["Content-Security-Policy"]


def test_wheel_is_complete(tmp_path: Path) -> None:
    """Docker installs the wheel: every source and static file must be in it."""
    # From a copy: leftovers of an earlier build would end up in the wheel.
    project = tmp_path / "project"
    shutil.copytree(_PACKAGE, project / "src" / "mailarchive")
    shutil.copy(_ROOT / "pyproject.toml", project)

    result = subprocess.run(
        [sys.executable, "-m", "pip", "wheel", "--no-deps", "-q", "-w", str(tmp_path), str(project)],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr

    with zipfile.ZipFile(next(tmp_path.glob("mailarchive-*.whl"))) as zf:
        names = set(zf.namelist())

    expected = {
        path.relative_to(_PACKAGE.parent).as_posix()
        for path in _PACKAGE.rglob("*")
        if path.is_file() and "__pycache__" not in path.parts and not path.name.startswith(".")
    }
    assert expected <= names
