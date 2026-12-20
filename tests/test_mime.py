"""MIME parsing, on clean and broken emails."""
import random
from email.message import EmailMessage

import pytest

from mailarchive.drivers.mime import Address, content_hash, parse_mail
from mailarchive.drivers.text import decode_bytes, decode_text, html_to_text

_JAN_1 = 1704103200  # 2024-01-01 10:00 UTC
_PNG = b"\x89PNG fake"


def _full_mail() -> bytes:
    """mixed( related( alternative(plain, html), image ), pdf, eml )"""
    inner = EmailMessage()
    inner["Subject"] = "Inner"
    inner.set_content("inner body")

    mail = EmailMessage()
    mail["Message-ID"] = "<m1@x.com>"
    mail["References"] = "<r1@x.com> <r2@x.com>"
    mail["X-GM-THRID"] = "123"
    mail["X-Gmail-Labels"] = 'Inbox,"a, b",Férias,Inbox'
    mail["Date"] = "Mon, 01 Jan 2024 11:00:00 +0100"
    mail["From"] = "João Silva <joao@x.com>"
    mail["To"] = '"Doe, Jane" <jane@x.com>, bob@x.com'
    mail["Cc"] = "eve@x.com"
    mail["Subject"] = "Olá 🎉 " + "long " * 20
    mail.set_content("plain olá")
    mail.add_alternative('<p>html olá</p><img src="cid:img1">', subtype="html")

    related = mail.get_payload()[1]  # type: ignore[index]
    assert isinstance(related, EmailMessage)
    related.add_related(_PNG, "image", "png", cid="<img1>")

    mail.add_attachment(b"%PDF", maintype="application", subtype="pdf", filename="conta março.pdf")
    mail.add_attachment(inner)
    return mail.as_bytes()


def _mail(headers: str, body: bytes = b"x") -> bytes:
    return headers.encode() + b"\n\n" + body


def test_full_mail() -> None:
    mail = parse_mail(_full_mail())

    assert mail.message_id == "m1@x.com"
    assert mail.gmail_thread == "123"
    assert mail.references == ("r1@x.com", "r2@x.com")
    assert mail.labels == ("Inbox", "a, b", "Férias")
    assert mail.date == _JAN_1
    assert mail.senders == (Address("João Silva", "joao@x.com"),)
    assert mail.recipients == (
        Address("Doe, Jane", "jane@x.com"), Address("", "bob@x.com"), Address("", "eve@x.com"),
    )
    assert (len(mail.to), mail.cc, mail.bcc) == (2, (Address("", "eve@x.com"),), ())
    assert mail.subject == ("Olá 🎉 " + "long " * 20).strip()
    assert mail.text.strip() == "plain olá"
    assert mail.html is not None and "html olá" in mail.html

    image, pdf, embedded = mail.attachments
    assert (image.data, image.content_id, image.is_inline) == (_PNG, "img1", True)
    assert (pdf.name, pdf.data, pdf.is_inline) == ("conta março.pdf", b"%PDF", False)
    assert embedded.name == "attachment.eml" and b"inner body" in embedded.data


@pytest.mark.parametrize(
    ("other", "expected"),
    [
        (b"A: 1\nB: 2\n\nbody", True),  # No labels.
        (b"A: 1\nx-gmail-labels: c,\n d,\n\te\nB: 2\n\nbody", True),  # Folded.
        (b"A: 1\nX-Gmail-Labels: a\nB: 3\n\nbody", False),
        (b"A: 1\nX-Gmail-Labels: a\nB: 2\n\nbody\nX-Gmail-Labels: z\n", False),  # In the body.
    ],
)
def test_content_hash(other: bytes, expected: bool) -> None:
    assert (content_hash(b"A: 1\nX-Gmail-Labels: a\nB: 2\n\nbody") == content_hash(other)) == expected


def test_embedded_mail_with_broken_header() -> None:
    raw = _mail("Content-Type: message/rfc822", b"Content-Type: \r\next/plain\n\ninner body")
    assert b"inner body" in parse_mail(raw).attachments[0].data


def test_empty_mail() -> None:
    mail = parse_mail(b"")
    assert (mail.message_id, mail.date, mail.senders, mail.subject, mail.text) == (
        None, None, (), "", "",
    )


def test_html_only() -> None:
    mail = parse_mail(_mail("Content-Type: text/html", b"<style>p{}</style><p>a&amp;b</p><p>c</p>"))
    assert mail.text == "a&b\nc"


def test_text_around_image_is_kept() -> None:
    """Apple Mail style: text, image, HTML."""
    raw = _mail(
        'Content-Type: multipart/mixed; boundary="b"',
        b"--b\nContent-Type: text/plain\n\n1 < 2\n"
        b"--b\nContent-Type: image/png\n\nimg\n"
        b"--b\nContent-Type: text/html\n\n<b>end</b>\n--b--\n",
    )
    mail = parse_mail(raw)
    assert "1 < 2" in mail.text and "end" in mail.text
    assert mail.html is not None and "1 &lt; 2" in mail.html and "<b>end</b>" in mail.html
    assert [item.name for item in mail.attachments] == ["attachment.png"]


def test_named_text_is_attachment() -> None:
    mail = parse_mail(_mail('Content-Type: text/plain; name="notes.txt"', b"hi"))
    assert mail.text == ""
    assert (mail.attachments[0].name, mail.attachments[0].data) == ("notes.txt", b"hi")


@pytest.mark.parametrize(
    ("name", "expected"),
    [("../../etc/passwd", "passwd"), ("C:\\\\x\\\\a.txt", "a.txt"), ("..", "attachment.bin")],
)
def test_unsafe_file_name(name: str, expected: str) -> None:
    raw = _mail(f'Content-Type: application/x-none; name="{name}"')
    assert parse_mail(raw).attachments[0].name == expected


@pytest.mark.parametrize("charset", ["utf-8", "latin-1"])
@pytest.mark.parametrize(
    "header",
    ['Content-Type: application/pdf; name="conta março.pdf"',
     'Content-Type: application/pdf\nContent-Disposition: attachment; filename="conta março.pdf"'],
)
def test_raw_8bit_file_name(header: str, charset: str) -> None:
    raw = f"{header}\n\nx".encode(charset)
    assert parse_mail(raw).attachments[0].name == "conta março.pdf"


def test_file_name_mixing_encodings() -> None:
    raw = _mail("Content-Type: application/pdf; name*=utf-8''mar%C3%A7o-março.pdf")
    assert parse_mail(raw).attachments[0].name == "março-março.pdf"


def test_date_fallbacks() -> None:
    received = "Received: by x; Mon, 01 Jan 2024 10:00:00 +0000"
    assert parse_mail(_mail(f"Date: garbage\n{received}")).date == _JAN_1
    assert parse_mail(_mail("Date: Mon, 01 Jan 2024 10:00:00 -0000")).date == _JAN_1
    assert parse_mail(_mail("Date: garbage")).date is None


def test_loose_headers() -> None:
    mail = parse_mail(_mail("Message-ID: bare@x\nIn-Reply-To: <p@x>\nFrom: undisclosed"))
    assert mail.message_id == "bare@x"
    assert mail.references == ("p@x",)
    assert "undisclosed" in (mail.senders[0].name, mail.senders[0].email)


def test_raw_8bit_header() -> None:
    assert parse_mail(_mail("Subject: Olá")).subject == "Olá"
    assert parse_mail("Subject: Olá\n\n".encode("latin-1")).subject == "Olá"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("=?utf-8?Q?Ol=C3=A1?= Ana", "Olá Ana"),
        ("=?utf-8?B?T2w=?=\n =?utf-8?B?w6E=?=", "Olá"),
        ("=?utf-8?Q?=C3?= =?utf-8?Q?=A1?=", "á"),  # Character split across words.
        ("=?nope?Q?Ol=C3=A1?=", "Olá"),
        ("=?utf-8?B?x?=", "=?utf-8?B?x?="),
        (r"C:\users =?utf-8?Q?=C3=A1?=", r"C:\users á"),
    ],
)
def test_decode_text(raw: str, expected: str) -> None:
    assert decode_text(raw) == expected


@pytest.mark.parametrize(
    ("data", "charset", "expected"),
    [
        ("á".encode(), None, "á"),
        ("á".encode("latin-1"), "us-ascii", "á"),
        (b"\x93hi\x94", "iso-8859-1", "“hi”"),
        ("á".encode(), "no-such-charset", "á"),
        (b"a\x00b", "utf-8", "ab"),
    ],
)
def test_decode_bytes(data: bytes, charset: str | None, expected: str) -> None:
    assert decode_bytes(data, charset) == expected


def test_html_to_text_broken() -> None:
    assert html_to_text("<p>a<![foo <b>b") .startswith("a")
    assert html_to_text("a<script>x()</script>b") == "ab"


def test_mutated_mail_never_raises() -> None:
    """Random damage; output must stay storable as UTF-8."""
    rng = random.Random(0)
    original = _full_mail()

    for _ in range(3000):
        data = bytearray(original)
        for _ in range(rng.randint(1, 30)):
            data[rng.randrange(len(data))] = rng.randrange(256)

        mail = parse_mail(bytes(data))
        repr((mail.labels, mail.senders)).encode()
        for text in (mail.subject, mail.text, mail.html or "", *mail.labels):
            text.encode()
        for item in mail.attachments:
            item.name.encode()


def test_content_hash_crlf() -> None:
    """Labels as the last header."""
    assert content_hash(b"A: 1\r\nX-Gmail-Labels: a\r\n\r\nbody") == content_hash(b"A: 1\r\n\r\nbody")
