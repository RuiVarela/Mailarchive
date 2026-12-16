"""Zip access and mbox splitting."""
import io
import zipfile
from pathlib import Path

import pytest

from mailarchive.drivers.archive import ArchiveError, list_mboxes, open_mbox
from mailarchive.drivers.mbox import split_messages

_SEP = b"From 17@xxx Mon Jan 01 10:00:00 +0000 2024\n"
_MBOX = _SEP + b"Subject: 1\n\none\n\n" + _SEP + b"Subject: 2\n\ntwo\n\n"
_MEMBER = "Takeout/Mail/All mail.mbox"


def _split(data: bytes) -> list[bytes]:
    return [message.data for message in split_messages(io.BytesIO(data))]


def _zip(path: Path, members: dict[str, bytes]) -> Path:
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, data in members.items():
            zf.writestr(name, data)
    return path


def test_split() -> None:
    assert _split(_MBOX) == [b"Subject: 1\n\none\n", b"Subject: 2\n\ntwo\n"]
    assert _split(_MBOX.replace(b"\n", b"\r\n"))[1] == b"Subject: 2\r\n\r\ntwo\r\n"


def test_split_edges() -> None:
    assert _split(b"") == []
    assert _split(b"not an mbox\n") == []
    assert _split(_SEP) == [b""]
    assert _split(_SEP + b"Subject: 1\n\nno newline") == [b"Subject: 1\n\nno newline"]


def test_classic_separator() -> None:
    classic = b"From ana@x.com Mon Jan  1 10:00:00 2024\n"
    assert len(_split(classic + b"A: 1\n\nx\n\n" + classic + b"A: 2\n\ny\n")) == 2


@pytest.mark.parametrize(
    "body",
    [
        b"x\n\nFrom here it works\n",  # No date.
        b"x\n" + _SEP,  # No blank line before.
    ],
)
def test_from_in_body(body: bytes) -> None:
    data = b"Subject: 1\n\n" + body
    assert _split(_SEP + data) == [data]


def test_unescape() -> None:
    body = b">From a\n>>From b\n> From c\n"
    assert _split(_SEP + b"A: 1\n\n" + body) == [b"A: 1\n\nFrom a\n>From b\n> From c\n"]


def test_progress_reaches_total() -> None:
    ends = [message.end for message in split_messages(io.BytesIO(_MBOX))]
    assert ends == [len(_MBOX) // 2, len(_MBOX)]


def test_zip_equals_plain(tmp_path: Path) -> None:
    plain = tmp_path / "a.mbox"
    plain.write_bytes(_MBOX)
    zipped = _zip(tmp_path / "takeout.zip", {_MEMBER: _MBOX})

    for path in (plain, zipped):
        [entry] = list_mboxes(path)
        assert entry.size == len(_MBOX)
        with open_mbox(entry) as stream:
            assert [m.data for m in split_messages(stream)] == _split(_MBOX)


def test_list_skips_others(tmp_path: Path) -> None:
    path = _zip(
        tmp_path / "t.ZIP",
        {"a.mbox": b"", "b.MBOX": b"", "c.html": b"", "__MACOSX/a.mbox": b"", "x/._a.mbox": b""},
    )
    assert [entry.member for entry in list_mboxes(path)] == ["a.mbox", "b.MBOX"]
    assert list_mboxes(tmp_path / "notes.txt") == []


def test_not_a_zip(tmp_path: Path) -> None:
    path = tmp_path / "t.zip"
    path.write_bytes(b"nope")
    with pytest.raises(ArchiveError):
        list_mboxes(path)


def test_corrupt_member(tmp_path: Path) -> None:
    """Damage found while reading, not when listing."""
    path = _zip(tmp_path / "t.zip", {"a.mbox": _MBOX * 50})
    data = bytearray(path.read_bytes())
    data[60:70] = b"\xff" * 10
    path.write_bytes(data)

    [entry] = list_mboxes(path)
    with pytest.raises(ArchiveError), open_mbox(entry) as stream:
        list(split_messages(stream))
