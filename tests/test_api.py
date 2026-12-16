"""HTTP behavior."""
import time
from http import HTTPStatus
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from mailarchive.app import create_app
from mailarchive.config import Config
from tests.conftest import DEFAULT_USER, HEADER, make_mail, make_mbox

Settings = dict[str, Any]
_ME = "/api/me"
_INGEST = "/api/ingest"
_INGEST_STATUS = "/api/ingest/status"
_POLL_TRIES = 500
_POLL_SECONDS = 0.01


@pytest.fixture
def client(header_settings: Settings, default_settings: Settings) -> TestClient:
    """Both groups configured."""
    return TestClient(create_app(Config(**header_settings, **default_settings)))


def test_known_and_default_user(client: TestClient) -> None:
    # Exact body: folder paths must not leak.
    state = {"has_index": False, "source_changed": False}
    assert client.get(_ME, headers={HEADER: "ana"}).json() == {"user": "ana", **state}
    assert client.get(_ME).json() == {"user": DEFAULT_USER, **state}


@pytest.mark.parametrize(
    ("value", "status"),
    [
        ("../ana", HTTPStatus.BAD_REQUEST),
        ("", HTTPStatus.BAD_REQUEST),
        ("eve", HTTPStatus.FORBIDDEN),
    ],
)
def test_rejected_user(client: TestClient, value: str, status: HTTPStatus) -> None:
    assert client.get(_ME, headers={HEADER: value}).status_code == status


def test_duplicate_headers(client: TestClient) -> None:
    response = client.get(_ME, headers=[(HEADER, "ana"), (HEADER, "me")])
    assert response.status_code == HTTPStatus.BAD_REQUEST


def test_no_header_no_default(header_settings: Settings) -> None:
    client = TestClient(create_app(Config(**header_settings)))
    assert client.get(_ME).status_code == HTTPStatus.UNAUTHORIZED


def test_header_ignored_if_not_configured(default_settings: Settings) -> None:
    client = TestClient(create_app(Config(**default_settings)))
    assert client.get(_ME, headers={HEADER: "ana"}).json()["user"] == DEFAULT_USER


def test_ingest_is_per_user(client: TestClient, source_root: Path) -> None:
    """Ana's ingestion does not show up for the default user."""
    (source_root / "ana" / "a.mbox").write_bytes(make_mbox(make_mail(1)))
    ana = {HEADER: "ana"}

    assert client.post(_INGEST, headers=ana).status_code == HTTPStatus.ACCEPTED
    for _ in range(_POLL_TRIES):
        status = client.get(_INGEST_STATUS, headers=ana).json()
        if status["messages"] and status["status"] == "idle":
            break
        time.sleep(_POLL_SECONDS)

    assert (status["status"], status["messages"]) == ("idle", 1)
    assert client.get(_INGEST_STATUS).json()["messages"] == 0
    assert client.get(_ME, headers=ana).json()["has_index"]


@pytest.mark.parametrize(("method", "url"), [("POST", "/api/ingest"), ("GET", "/api/ingest/status")])
def test_ingest_needs_user(client: TestClient, method: str, url: str) -> None:
    response = client.request(method, url, headers={HEADER: "eve"})
    assert response.status_code == HTTPStatus.FORBIDDEN
