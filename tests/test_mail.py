"""Mail endpoints, on a real index."""
import base64
import email
import random
import zlib
from email.message import EmailMessage
from http import HTTPStatus
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from mailarchive.app import create_app
from mailarchive.config import Config
from mailarchive.drivers import mime
from mailarchive.services import mail as mail_service
from mailarchive.storage import source
from mailarchive.storage import index_writer
from mailarchive.storage.index_writer import IndexWriter
from mailarchive.types import UserContext
from tests.conftest import HEADER, make_mail

_ANA = {HEADER: "ana"}
_BOB = {HEADER: "bob@example.com"}
_PNG = b"\x89PNG fake"


@pytest.fixture
def client(header_settings: dict[str, Any]) -> TestClient:
    """Header users only."""
    return TestClient(create_app(Config(**header_settings)))


# Parsing allowed: only while _index() runs.
_indexing = [False]


@pytest.fixture(autouse=True)
def _no_parsing_after_import(monkeypatch: pytest.MonkeyPatch) -> None:
    """Reading mail must never parse it: that is done once, at import."""
    real = email.message_from_bytes

    def parse(data: bytes) -> Any:
        assert _indexing[0], "Parsed outside import"
        return real(data)

    monkeypatch.setattr(mime, "message_from_bytes", parse)


def _index(tmp_path: Path, user: str, *mails: bytes) -> None:
    _indexing[0] = True
    try:
        with IndexWriter(tmp_path / "data" / user) as writer:
            for data in mails:
                writer.add(data)
            writer.finish([source.SourceStamp("a.mbox", 1, 1)])
    finally:
        _indexing[0] = False


def _day(day: int) -> str:
    return f"{day:02} Jan 2024 10:00:00 +0000"


def _rich_mail() -> bytes:
    """HTML with two inline images, and a PDF."""
    mail = EmailMessage()
    mail["Message-ID"] = "<rich@x>"
    mail["Subject"] = "Rich"
    mail.set_content("plain")
    mail.add_alternative(
        '<script>x()</script><img src="cid:i1"><img src="cid:i10"><img src="http://spy/x.png">',
        subtype="html",
    )
    html = mail.get_payload()[1]  # type: ignore[index]
    assert isinstance(html, EmailMessage)
    html.add_related(_PNG, "image", "png", cid="<i1>")
    html.add_related(b"GIF", "image", "gif", cid="<i10>")
    mail.add_attachment(b"%PDF", maintype="application", subtype="pdf", filename='a"ç.pdf')
    return mail.as_bytes()


def _threads(client: TestClient, **params: str) -> Any:
    response = client.get("/api/threads", params=params, headers=_ANA)
    assert response.status_code == HTTPStatus.OK
    return response.json()


def _subjects(client: TestClient, query: str) -> list[str]:
    return [thread["subject"] for thread in _threads(client, q=query)["threads"]]


def _all_messages(client: TestClient) -> list[Any]:
    return [
        message
        for thread in _threads(client)["threads"]
        for message in client.get(f"/api/threads/{thread['key']}", headers=_ANA).json()["messages"]
    ]


def _first_message(client: TestClient) -> Any:
    [thread] = _threads(client)["threads"]
    return client.get(f"/api/threads/{thread['key']}", headers=_ANA).json()["messages"][0]


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("", ["Three", "Two", "One"]),
        ("ferias", ["One"]),
        ("FÉRIAS março", ["One"]),
        ('"em março"', ["One"]),
        ('"março em"', []),
        ("fer*", ["One"]),
        ("fer", []),
        ("from:jose", ["Two"]),
        ("from:ana", ["Three", "One"]),
        ("to:ana", ["Two"]),
        ("subject:two", ["Two"]),
        ("subject:março", []),
        ("label:FERIAS", ["One"]),
        ("label:feri", []),
        ("after:2024-01-02", ["Three", "Two"]),
        ("before:2024-01-02", ["One"]),
        ("after:2024-01-02 before:2024-01-03 from:jose", ["Two"]),
        ("has:attachment", ["Three"]),
        ("from:ana ferias has:attachment", []),
    ],
)
def test_search(client: TestClient, tmp_path: Path, query: str, expected: list[str]) -> None:
    _index(
        tmp_path, "ana",
        make_mail(1, "boas férias em março", Subject="One", Date=_day(1), X_Gmail_Labels="Férias"),
        make_mail(2, Subject="Two", Date=_day(2), From="José <j@x.com>", To="ana@x.com"),
        make_mail(3, Subject="Three", Date=_day(3), Content_Type='image/png; name="p.png"'),
    )
    assert _subjects(client, query) == expected


def test_malformed_queries_never_fail(client: TestClient, tmp_path: Path) -> None:
    _index(tmp_path, "ana", make_mail(1))
    rng = random.Random(0)
    pieces = [
        '"', "*", ":", "(", ")", "^", "+", "-", "{", "'", "%", "\\", "\x00", " ", "AND", "OR",
        "NOT", "NEAR(", "from:", "subject:", "label:", "before:", "has:", "a", "é", "²", "\u0301",
    ]
    for _ in range(1000):
        _threads(client, q="".join(rng.choices(pieces, k=rng.randint(1, 8))))


def test_thread_list(client: TestClient, tmp_path: Path) -> None:
    """One line per conversation; the snippet shows the match."""
    _index(
        tmp_path, "ana",
        make_mail(1, "needle here", Date=_day(1), X_GM_THRID="7"),
        make_mail(2, "latest", Date=_day(2), X_GM_THRID="7", From="bob@x.com"),
    )
    [thread] = _threads(client)["threads"]
    assert (thread["count"], thread["senders"]) == (2, ["ana@x.com", "bob@x.com"])
    assert (thread["snippet"], thread["date"], thread["has_attachment"]) == (
        "latest", 1704189600, False,
    )
    assert _threads(client, q="needle")["threads"][0]["snippet"] == "needle here"


def test_paging(client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Every conversation once, also with equal and unknown dates."""
    monkeypatch.setattr(mail_service, "_PAGE_SIZE", 2)
    mails = [make_mail(n, Date=_day(1)) for n in range(3)] + [make_mail(n) for n in range(3, 6)]
    _index(tmp_path, "ana", *mails)

    subjects: list[str] = []
    params: dict[str, str] = {"q": "hello"}
    for _ in range(3):
        page = _threads(client, **params)
        subjects += [thread["subject"] for thread in page["threads"]]
        params["cursor"] = page["next_cursor"]

    assert params["cursor"] is None
    assert subjects == [f"Mail {n}" for n in (2, 1, 0, 5, 4, 3)]


@pytest.mark.parametrize("cursor", ["x", "1", "1_2_3", "1_" + "9" * 30])
def test_invalid_cursor(client: TestClient, tmp_path: Path, cursor: str) -> None:
    _index(tmp_path, "ana", make_mail(1))
    response = client.get("/api/threads", params={"cursor": cursor}, headers=_ANA)
    assert response.status_code == HTTPStatus.BAD_REQUEST


def test_labels(client: TestClient, tmp_path: Path) -> None:
    """Counts conversations, not emails."""
    _index(
        tmp_path, "ana",
        make_mail(1, X_GM_THRID="7", X_Gmail_Labels="Work,Água"),
        make_mail(2, X_GM_THRID="7", X_Gmail_Labels="Work"),
        make_mail(3),
    )
    assert client.get("/api/labels", headers=_ANA).json() == [
        {"name": "Água", "kind": "user", "count": 1}, {"name": "Work", "kind": "user", "count": 1},
    ]
    assert len(_threads(client, label="Work")["threads"]) == 1


def test_gmail_labels_come_first(client: TestClient, tmp_path: Path) -> None:
    """In Gmail's order, categories last; then the user's, by name."""
    labels = "Archive/Sent,Trash,Category Updates,Zoo,Category Forums,Sent,Inbox"
    _index(tmp_path, "ana", make_mail(1, X_Gmail_Labels=labels))

    found = client.get("/api/labels", headers=_ANA).json()
    assert [(label["name"], label["kind"]) for label in found] == [
        ("Inbox", "system"), ("Sent", "system"), ("Trash", "system"),
        ("Category Forums", "system"), ("Category Updates", "system"),
        ("Archive/Sent", "user"), ("Zoo", "user"),
    ]


def test_thread(client: TestClient, tmp_path: Path) -> None:
    _index(
        tmp_path, "ana",
        make_mail(2, "reply", References="<1@x>", Date=_day(2)),
        make_mail(
            1, "first", Date=_day(1), X_Gmail_Labels="Work",
            To="bob@x.com", Cc="eve@x.com", Bcc="Zé <ze@x.com>",
        ),
    )
    [summary] = _threads(client)["threads"]
    thread = client.get(f"/api/threads/{summary['key']}", headers=_ANA).json()

    assert thread["subject"] == "Mail 1"
    assert [message["preview"].strip() for message in thread["messages"]] == ["first", "reply"]
    first = thread["messages"][0]
    assert (first["sender"], first["to"], first["cc"], first["bcc"]) == (
        "ana@x.com", "bob@x.com", "eve@x.com", "Zé <ze@x.com>",
    )
    assert (first["labels"], first["content_type"], first["attachments"]) == (["Work"], "text", [])


def test_thread_has_no_bodies(client: TestClient, tmp_path: Path) -> None:
    """Bodies load on demand: long threads stay small. Preview only."""
    _index(
        tmp_path, "ana", make_mail(1, "word " * 1000, Date=_day(1)),
        make_mail(2, "<p>x</p>", Content_Type="text/html", References="<1@x>", Date=_day(2)),
    )
    [summary] = _threads(client)["threads"]
    response = client.get(f"/api/threads/{summary['key']}", headers=_ANA)
    first, second = response.json()["messages"]

    assert len(first["preview"]) == index_writer.PREVIEW_CHARS
    assert (first["content_type"], second["content_type"]) == ("text", "html")
    assert not {"text", "reply_text", "has_html"} & first.keys()

    # Large responses compress.
    text = client.get(f"/api/messages/{first['key']}/text", headers=_ANA)
    assert text.headers["Content-Encoding"] == "gzip"


def test_thread_reads_no_body(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Preview stored at import: a thread never decompresses its bodies."""
    _index(tmp_path, "ana", make_mail(1, "hello"))
    [summary] = _threads(client)["threads"]

    def decompress(data: bytes) -> bytes:
        raise AssertionError("Body decompressed")

    monkeypatch.setattr(zlib, "decompress", decompress)
    thread = client.get(f"/api/threads/{summary['key']}", headers=_ANA).json()
    assert thread["messages"][0]["preview"].strip() == "hello"


def test_text(client: TestClient, tmp_path: Path) -> None:
    _index(tmp_path, "ana", make_mail(1, _QUOTED_TEXT, Subject="Re: x"))
    url = f"/api/messages/{_first_message(client)['key']}/text"

    full = client.get(url, headers=_ANA)
    assert full.text.strip() == _QUOTED_TEXT
    assert full.headers["Content-Type"] == "text/plain; charset=utf-8"
    assert full.headers["X-Content-Type-Options"] == "nosniff"
    assert client.get(f"{url}?view=reply", headers=_ANA).text == "Thanks!"
    assert client.get("/api/messages/nope/text", headers=_ANA).status_code == HTTPStatus.NOT_FOUND


def test_html(client: TestClient, tmp_path: Path) -> None:
    _index(tmp_path, "ana", _rich_mail())
    url = f"/api/messages/{_first_message(client)['key']}/html"

    response = client.get(url, headers=_ANA)
    assert f'src="data:image/png;base64,{base64.b64encode(_PNG).decode()}"' in response.text
    assert 'src="data:image/gif;base64,R0lG"' in response.text
    assert "cid:" not in response.text

    csp = response.headers["Content-Security-Policy"]
    assert "default-src 'none'" in csp and "allow-scripts" not in csp
    assert csp.startswith("sandbox ") and csp.endswith("img-src data: http: https:")


def test_attachments(client: TestClient, tmp_path: Path) -> None:
    _index(tmp_path, "ana", _rich_mail())
    message = _first_message(client)
    files = message["attachments"]
    assert [(item["size"], item["is_inline"]) for item in files] == [
        (len(_PNG), True), (3, True), (4, False),
    ]

    url = f"/api/messages/{message['key']}/attachments"
    response = client.get(f"{url}/2", headers=_ANA)
    assert response.content == b"%PDF"
    assert response.headers["Content-Disposition"] == "attachment; filename*=UTF-8''a%22%C3%A7.pdf"
    assert response.headers["Content-Type"] == "application/octet-stream"
    assert response.headers["X-Content-Type-Options"] == "nosniff"

    for number in (-1, 3):
        assert client.get(f"{url}/{number}", headers=_ANA).status_code == HTTPStatus.NOT_FOUND


_QUOTED_TEXT = "Thanks!\n\nOn Mon, Ana wrote:\n> hello"


@pytest.mark.parametrize(("subject", "expected"), [("Re: x", "Thanks!"), ("Fwd: x", _QUOTED_TEXT)])
def test_reply_text(client: TestClient, tmp_path: Path, subject: str, expected: str) -> None:
    """Forwards stay whole: the original is the point."""
    _index(tmp_path, "ana", make_mail(1, _QUOTED_TEXT, Subject=subject))
    message = _first_message(client)
    reply = client.get(f"/api/messages/{message['key']}/text?view=reply", headers=_ANA).text
    assert (reply.strip(), message["has_quote"]) == (expected, expected != _QUOTED_TEXT)


def test_one_content_type(client: TestClient, tmp_path: Path) -> None:
    """An email is HTML or text, never both."""
    _index(tmp_path, "ana", make_mail(1, "<p>x</p>", Content_Type="text/html"), make_mail(2, "x"))
    keys = {message["content_type"]: message["key"] for message in _all_messages(client)}

    for content_type, other in (("html", "text"), ("text", "html")):
        url = f"/api/messages/{keys[content_type]}"
        assert client.get(f"{url}/{content_type}", headers=_ANA).status_code == HTTPStatus.OK
        assert client.get(f"{url}/{other}", headers=_ANA).status_code == HTTPStatus.NOT_FOUND


def test_reply_html(client: TestClient, tmp_path: Path) -> None:
    html = '<p>Thanks!</p><div class="gmail_quote">hello</div>'
    _index(tmp_path, "ana", make_mail(1, html, Content_Type="text/html"))
    message = _first_message(client)
    assert message["has_quote"]

    url = f"/api/messages/{message['key']}/html"
    assert "hello" in client.get(url, headers=_ANA).text
    reply = client.get(url, params={"view": "reply"}, headers=_ANA).text
    assert "Thanks!" in reply and "hello" not in reply


def test_text_mail_has_no_html(client: TestClient, tmp_path: Path) -> None:
    _index(tmp_path, "ana", make_mail(1))
    url = f"/api/messages/{_first_message(client)['key']}/html"
    assert client.get(url, headers=_ANA).status_code == HTTPStatus.NOT_FOUND


def test_users_are_isolated(client: TestClient, tmp_path: Path) -> None:
    _index(tmp_path, "ana", _rich_mail())
    _index(tmp_path, "bob@example.com", make_mail(1))
    [thread] = _threads(client)["threads"]
    message = f"/api/messages/{_first_message(client)['key']}"

    for url in (f"/api/threads/{thread['key']}", f"{message}/html", f"{message}/attachments/2"):
        assert client.get(url, headers=_ANA).status_code == HTTPStatus.OK
        assert client.get(url, headers=_BOB).status_code == HTTPStatus.NOT_FOUND

    found = client.get("/api/threads", params={"q": "rich"}, headers=_BOB).json()
    assert found["threads"] == []


@pytest.mark.parametrize(
    "url",
    ["/api/labels", "/api/threads", "/api/threads/k", "/api/messages/k/html",
     "/api/messages/k/attachments/0"],
)
def test_needs_user_and_index(client: TestClient, url: str) -> None:
    assert client.get(url).status_code == HTTPStatus.UNAUTHORIZED
    assert client.get(url, headers={HEADER: "eve"}).status_code == HTTPStatus.FORBIDDEN
    assert client.get(url, headers=_ANA).status_code == HTTPStatus.CONFLICT
