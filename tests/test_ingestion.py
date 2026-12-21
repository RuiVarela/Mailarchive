"""Ingestion: from source files to a finished index."""
import logging
import os
import sqlite3
import time
import zipfile
import zlib
from collections.abc import Generator
from contextlib import closing
from pathlib import Path
from threading import Event
from typing import Any

import pytest

from mailarchive.drivers import mime
from mailarchive.services import ingestion
from mailarchive.services.ingestion import IngestionManager
from mailarchive.storage import index_writer, schema, source
from mailarchive.types import IngestProgressDict, IngestStatus, UserContext
from tests.conftest import make_mail, make_mbox

_ACTIVE = (IngestStatus.QUEUED, IngestStatus.RUNNING)
_TIMEOUT = 10.0


@pytest.fixture
def user(tmp_path: Path) -> UserContext:
    """User with an empty source folder."""
    source_dir = tmp_path / "source"
    source_dir.mkdir()
    return UserContext("ana", source_dir, tmp_path / "data" / "ana")


@pytest.fixture
def manager() -> Generator[IngestionManager, None, None]:
    """Manager, stopped after the test."""
    result = IngestionManager()
    yield result
    result.stop()


def _wait(manager: IngestionManager, user: UserContext) -> IngestProgressDict:
    deadline = time.monotonic() + _TIMEOUT
    while time.monotonic() < deadline:
        status = manager.status(user)
        if status["status"] not in _ACTIVE:
            return status
        time.sleep(0.01)
    raise AssertionError("Ingestion did not end")


def _ingest(manager: IngestionManager, user: UserContext) -> IngestProgressDict:
    manager.start(user)
    return _wait(manager, user)


def _query(user: UserContext, sql: str) -> list[Any]:
    with closing(sqlite3.connect(schema.index_path(user.data_dir))) as db:
        return db.execute(sql).fetchall()


def _write(user: UserContext, name: str, *mails: bytes) -> Path:
    path = user.source_dir / name
    path.write_bytes(make_mbox(*mails))
    return path


def test_tables(manager: IngestionManager, user: UserContext) -> None:
    mail = make_mail(
        1, "férias em março", X_GM_THRID="7", X_Gmail_Labels="Inbox,Work",
        To="bob@x.com", Date="Mon, 01 Jan 2024 10:00:00 +0000",
    )
    reply = make_mail(
        2, X_GM_THRID="7", X_Gmail_Labels="Inbox", Subject="Re: Mail 1",
        Date="Tue, 02 Jan 2024 10:00:00 +0000",
    )
    path = _write(user, "a.mbox", reply, mail)

    status = _ingest(manager, user)

    assert (status["status"], status["messages"], status["error"]) == ("idle", 2, None)
    assert status["done_bytes"] == status["total_bytes"] == path.stat().st_size
    assert _query(user, "SELECT subject, count, last_date FROM threads") == [
        ("Mail 1", 2, 1704189600)
    ]
    assert _query(
        user,
        "SELECT name, count(*) FROM labels JOIN message_labels ON label_id = id"
        " GROUP BY name ORDER BY name",
    ) == [("Inbox", 2), ("Work", 1)]
    [(content_type, text)] = _query(
        user, "SELECT content_type, content FROM bodies JOIN messages m ON m.id = message_id"
        " WHERE subject = 'Mail 1'",
    )
    assert (content_type, zlib.decompress(text).decode().strip()) == ("text", "férias em março")
    assert _query(user, "SELECT name FROM sqlite_master WHERE name = 'raw'") == []


def test_ignored_labels(user: UserContext) -> None:
    """One listed label is enough to leave an email out. Case does not matter."""
    _write(
        user, "a.mbox",
        make_mail(1, X_Gmail_Labels="Trash,Work"), make_mail(2, X_Gmail_Labels="Work"),
        make_mail(3, X_Gmail_Labels="Trash/Old"), make_mail(4),
    )
    manager = IngestionManager(ignored_labels=["trash"])
    status = _ingest(manager, user)
    manager.stop()

    assert (status["messages"], status["ignored"], status["skipped"]) == (3, 1, 0)
    assert _query(user, "SELECT subject FROM messages ORDER BY id") == [
        ("Mail 2",), ("Mail 3",), ("Mail 4",)
    ]
    assert _query(user, "SELECT name FROM labels ORDER BY name") == [("Trash/Old",), ("Work",)]
    assert _query(user, "SELECT count(*) FROM threads") == [(3,)]


def test_ignored_in_newest_file_wins(user: UserContext) -> None:
    """Trashed since the old Takeout: the old copy must not bring it back."""
    old = _write(user, "old.mbox", make_mail(1, X_Gmail_Labels="Inbox"), make_mail(2))
    os.utime(old, (1, 1))
    _write(user, "new.mbox", make_mail(1, X_Gmail_Labels="Trash"))

    manager = IngestionManager(ignored_labels=["Trash"])
    status = _ingest(manager, user)
    manager.stop()

    assert (status["messages"], status["ignored"]) == (1, 2)
    assert _query(user, "SELECT subject FROM messages") == [("Mail 2",)]


def test_stripped_labels(user: UserContext) -> None:
    """Imported without the label. Case does not matter; ignored labels still apply."""
    _write(
        user, "a.mbox",
        make_mail(1, X_Gmail_Labels="Opened,Work"), make_mail(2, X_Gmail_Labels="opened"),
        make_mail(3, X_Gmail_Labels="Opened/Old"), make_mail(4, X_Gmail_Labels="Trash,Opened"),
    )
    manager = IngestionManager(ignored_labels=["Trash"], stripped_labels=["OPENED"])
    status = _ingest(manager, user)
    manager.stop()

    assert (status["messages"], status["ignored"]) == (3, 1)
    assert _query(
        user,
        "SELECT name, count(*) FROM labels JOIN message_labels ON label_id = id"
        " GROUP BY name ORDER BY name",
    ) == [("Opened/Old", 1), ("Work", 1)]


def test_search_finds_body(manager: IngestionManager, user: UserContext) -> None:
    html = make_mail(2, "<p>Factura <b>anual</b></p>", Content_Type="text/html")
    _write(user, "a.mbox", make_mail(1, "boas férias"), html)
    _ingest(manager, user)

    def found(term: str) -> list[Any]:
        return _query(
            user,
            "SELECT m.subject FROM search JOIN messages m ON m.id = search.rowid"
            f" WHERE search MATCH '{term}'",
        )

    assert found("FERIAS") == [("Mail 1",)]
    assert found("anual") == [("Mail 2",)]
    assert found("ana") == [("Mail 1",), ("Mail 2",)]


def test_threads_without_gmail_id(manager: IngestionManager, user: UserContext) -> None:
    _write(
        user, "a.mbox",
        make_mail(1), make_mail(2, References="<1@x>"), make_mail(3, In_Reply_To="<1@x>"), make_mail(4),
    )
    _ingest(manager, user)
    assert _query(user, "SELECT count FROM threads ORDER BY count") == [(1,), (3,)]


def test_zip_and_duplicates(manager: IngestionManager, user: UserContext) -> None:
    """Newest file wins."""
    old = _write(user, "old.mbox", make_mail(1, X_Gmail_Labels="Old"), make_mail(2))
    os.utime(old, (1, 1))
    with zipfile.ZipFile(user.source_dir / "new.zip", "w") as zf:
        zf.writestr("Takeout/Mail/All.mbox", make_mbox(make_mail(1, X_Gmail_Labels="New")))

    status = _ingest(manager, user)

    assert (status["messages"], status["duplicates"]) == (2, 1)
    assert _query(user, "SELECT name FROM labels") == [("New",)]


def test_two_zips(manager: IngestionManager, user: UserContext) -> None:
    """A multi-part Takeout: each part a complete zip, each part's emails imported."""
    parts = {"takeout-1-001.zip": (make_mail(1), make_mail(2)), "takeout-1-002.zip": (make_mail(3),)}
    for name, mails in parts.items():
        with zipfile.ZipFile(user.source_dir / name, "w") as zf:
            zf.writestr("Takeout/Mail/All.mbox", make_mbox(*mails))

    status = _ingest(manager, user)

    assert (status["messages"], status["duplicates"], status["error"]) == (3, 0, None)
    assert _query(user, "SELECT subject FROM messages ORDER BY subject") == [
        ("Mail 1",), ("Mail 2",), ("Mail 3",)
    ]


def test_conflicting_duplicates_warn(
    manager: IngestionManager, user: UserContext, caplog: pytest.LogCaptureFixture
) -> None:
    """Same id: other labels are fine, other content is not."""
    _write(
        user, "a.mbox",
        make_mail(1, X_Gmail_Labels="Old"), make_mail(1, X_Gmail_Labels="New"), make_mail(1, "other"),
    )
    status = _ingest(manager, user)

    assert (status["messages"], status["duplicates"]) == (1, 2)
    assert status["warnings"] == [f"a.mbox: {ingestion._CONFLICTS.format(count=1)}"]
    assert "a.mbox: dropping email ending at byte" in caplog.text


def test_duplicate_leaves_no_empty_thread(manager: IngestionManager, user: UserContext) -> None:
    _write(user, "a.mbox", make_mail(1, X_GM_THRID="7"), make_mail(1, X_GM_THRID="8"))
    _ingest(manager, user)
    assert _query(user, "SELECT count FROM threads") == [(1,)]


def test_no_message_id(manager: IngestionManager, user: UserContext) -> None:
    """Different emails without an id are all kept."""
    _write(user, "a.mbox", *(make_mail(n, Message_ID="") for n in (1, 2, 2)))
    status = _ingest(manager, user)
    assert (status["messages"], status["duplicates"]) == (2, 1)


def test_bad_mail_is_skipped(
    manager: IngestionManager, user: UserContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = mime.parse_mail

    def parse(raw: bytes) -> Any:
        if b"poison" in raw:
            raise RecursionError
        return real(raw)

    monkeypatch.setattr(index_writer, "parse_mail", parse)
    _write(user, "a.mbox", make_mail(1), make_mail(2, "poison"), make_mail(3))

    status = _ingest(manager, user)
    assert (status["status"], status["messages"], status["skipped"]) == ("idle", 2, 1)


def test_skipped_mail_log_names_file(
    manager: IngestionManager,
    user: UserContext,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    def fail(_: bytes) -> None:
        raise RecursionError

    monkeypatch.setattr(index_writer, "parse_mail", fail)
    _write(user, "a.mbox", make_mail(1))
    _ingest(manager, user)

    [record] = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert "a.mbox" in record.getMessage()


def test_source_warnings(
    manager: IngestionManager, user: UserContext, caplog: pytest.LogCaptureFixture
) -> None:
    """Files that contribute nothing are reported; good ones are still ingested."""
    _write(user, "good.mbox", make_mail(1))
    (user.source_dir / "bad.mbox").write_bytes(b"garbage")
    (user.source_dir / "old.tgz").write_bytes(b"")
    with zipfile.ZipFile(user.source_dir / "photos.zip", "w") as zf:
        zf.writestr("Takeout/a.jpg", b"")
    with zipfile.ZipFile(user.source_dir / "mail.zip", "w") as zf:
        zf.writestr("Takeout/Empty.mbox", b"")

    status = _ingest(manager, user)

    assert (status["status"], status["messages"]) == ("idle", 1)
    assert set(status["warnings"]) == {
        f"old.tgz: {ingestion._UNSUPPORTED}",
        f"photos.zip: {ingestion._NO_MBOX}",
        f"bad.mbox: {ingestion._EMPTY_MBOX}",
        f"mail.zip/Takeout/Empty.mbox: {ingestion._EMPTY_MBOX}",
    }
    assert all(warning in caplog.text for warning in status["warnings"])


def test_warnings_reset_and_survive_failure(
    manager: IngestionManager, user: UserContext
) -> None:
    archive = user.source_dir / "takeout.tar.gz"
    archive.write_bytes(b"")

    status = _ingest(manager, user)
    assert status["error"] == ingestion._NO_FILES
    assert status["warnings"] == [f"takeout.tar.gz: {ingestion._UNSUPPORTED}"]

    archive.unlink()
    _write(user, "a.mbox", make_mail(1))
    assert _ingest(manager, user)["warnings"] == []


def test_failure_keeps_old_index(manager: IngestionManager, user: UserContext) -> None:
    path = _write(user, "a.mbox", make_mail(1))
    _ingest(manager, user)

    # Corrupt zip, then no emails, then no files.
    broken = user.source_dir / "b.zip"
    broken.write_bytes(b"nope")
    assert "b.zip" in (_ingest(manager, user)["error"] or "")

    broken.unlink()
    path.write_bytes(b"garbage")
    assert _ingest(manager, user)["error"] == ingestion._NO_MAIL

    path.unlink()
    assert _ingest(manager, user)["error"] == ingestion._NO_FILES

    assert _query(user, "SELECT count(*) FROM messages") == [(1,)]
    assert [path.name for path in user.data_dir.iterdir()] == ["index.db"]


def test_unexpected_error_hides_details(
    manager: IngestionManager, user: UserContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(*_: object) -> None:
        raise sqlite3.OperationalError("/secret/path")

    _write(user, "a.mbox", make_mail(1))
    monkeypatch.setattr(index_writer.IndexWriter, "finish", fail)

    status = _ingest(manager, user)
    assert (status["status"], status["error"]) == ("failed", ingestion._UNEXPECTED)


def test_user_state(manager: IngestionManager, user: UserContext) -> None:
    path = _write(user, "a.mbox", make_mail(1))

    # First visit starts ingestion.
    assert manager.user_state(user) == {"user": "ana", "has_index": False, "source_changed": False}
    _wait(manager, user)
    assert manager.user_state(user) == {"user": "ana", "has_index": True, "source_changed": False}

    _write(user, "b.mbox", make_mail(2))
    assert manager.user_state(user)["source_changed"]

    # Source removed: still readable, nothing to re-ingest.
    path.unlink()
    (user.source_dir / "b.mbox").unlink()
    assert manager.user_state(user) == {"user": "ana", "has_index": True, "source_changed": False}


def test_failed_first_run_is_not_retried(manager: IngestionManager, user: UserContext) -> None:
    manager.user_state(user)
    assert _wait(manager, user)["status"] == "failed"
    manager.user_state(user)
    assert manager.status(user)["status"] == "failed"


# 5: bodies had text and html; uncommitted, but some indexes were built with it.
_STALE_VERSION = 5


@pytest.mark.parametrize("damage", ["version", "stale", "garbage"])
def test_unusable_index_is_rebuilt(
    manager: IngestionManager, user: UserContext, damage: str
) -> None:
    _write(user, "a.mbox", make_mail(1))
    path = schema.index_path(user.data_dir)
    path.parent.mkdir(parents=True)

    if damage == "version":
        with closing(sqlite3.connect(path)) as db:
            db.execute("PRAGMA user_version = 999")
    elif damage == "stale":
        with closing(sqlite3.connect(path)) as db:
            db.execute("CREATE TABLE sources (name TEXT, size INTEGER, mtime INTEGER)")
            db.execute(f"PRAGMA user_version = {_STALE_VERSION}")
    else:
        path.write_bytes(b"garbage" * 1000)

    assert not manager.user_state(user)["has_index"]
    _wait(manager, user)
    assert manager.user_state(user)["has_index"]


def test_queue_and_stop(
    manager: IngestionManager, user: UserContext, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Second user waits; stop() aborts the first and leaves no file."""
    reading, release = Event(), Event()
    real = source.read_messages

    def slow(mailbox: Any) -> Any:
        reading.set()
        release.wait(_TIMEOUT)
        yield from real(mailbox)

    monkeypatch.setattr(source, "read_messages", slow)
    _write(user, "a.mbox", make_mail(1))
    other = UserContext("bob", user.source_dir, tmp_path / "data" / "bob")

    manager.start(user)
    manager.start(other)
    assert reading.wait(_TIMEOUT)
    assert manager.status(user)["phase"] == "reading"
    assert manager.status(other)["status"] == "queued"

    manager._stopping.set()
    release.set()
    manager.stop()
    assert manager.status(user)["status"] == "failed"
    assert list(user.data_dir.iterdir()) == []


def test_list_stamps(user: UserContext) -> None:
    for name in ("a.mbox", "sub/b.ZIP", ".hidden/c.mbox", ".d.zip", "e.txt"):
        path = user.source_dir / name
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(b"")
    (user.source_dir / "link.mbox").symlink_to(user.source_dir / "a.mbox")
    (user.source_dir / "folder.mbox").mkdir()

    assert {stamp.name for stamp in source.list_stamps(user.source_dir)} == {"a.mbox", "sub/b.ZIP"}
