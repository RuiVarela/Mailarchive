"""HTTP behavior."""
from http import HTTPStatus
from typing import Any

import pytest
from fastapi.testclient import TestClient

from mailarchive.app import create_app
from mailarchive.config import Config
from tests.conftest import DEFAULT_USER, HEADER

Settings = dict[str, Any]
_ME = "/api/me"


@pytest.fixture
def client(header_settings: Settings, default_settings: Settings) -> TestClient:
    """Both groups configured."""
    return TestClient(create_app(Config(**header_settings, **default_settings)))


def test_known_and_default_user(client: TestClient) -> None:
    # Exact body: folder paths must not leak.
    assert client.get(_ME, headers={HEADER: "ana"}).json() == {"user": "ana"}
    assert client.get(_ME).json() == {"user": DEFAULT_USER}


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
    assert client.get(_ME, headers={HEADER: "ana"}).json() == {"user": DEFAULT_USER}
