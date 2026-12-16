"""Decode email text: charsets, encoded headers, HTML. Never raises on bad input."""
import re
from email.errors import HeaderParseError
from email.header import decode_header
from html.parser import HTMLParser
from typing import Optional

_UTF8 = "utf-8"
_FALLBACK_CHARSET = "cp1252"

# Senders mislabel these; browsers also use the superset.
_SUPERSETS = {
    "iso-8859-1": "cp1252",
    "latin-1": "cp1252",
    "latin1": "cp1252",
    "gb2312": "gb18030",
    "gbk": "gb18030",
}

_HIDDEN_TAGS = frozenset({"script", "style"})
_BLOCK_TAGS = frozenset({
    "blockquote", "br", "div", "h1", "h2", "h3", "h4", "h5", "h6",
    "hr", "li", "ol", "p", "pre", "table", "td", "th", "tr", "ul",
})

_TAG = re.compile(r"<[^>]*>")
_SPACES = re.compile(r"[^\S\n]+")
_LINE_BREAKS = re.compile(r"\s*\n\s*")
_NEWLINE = re.compile(r"\r?\n")


def decode_bytes(data: bytes, charset: Optional[str]) -> str:
    """Try the declared charset, then UTF-8, then cp1252."""
    declared = (charset or _UTF8).strip().lower()
    if not declared.isascii():
        declared = _UTF8

    for name in (_SUPERSETS.get(declared, declared), _UTF8):
        try:
            return _storable(data.decode(name))
        except (LookupError, ValueError):
            continue

    return _storable(data.decode(_FALLBACK_CHARSET, "replace"))


def decode_text(value: str) -> str:
    """Unfold and decode a raw header: "=?utf-8?Q?Ol=C3=A1?=" → "Olá"."""
    value = _NEWLINE.sub("", value)

    # The email parser hides raw 8-bit bytes as surrogates.
    value = decode_bytes(value.encode(_UTF8, "surrogateescape"), _UTF8)

    try:
        chunks = decode_header(value)
    except (HeaderParseError, ValueError):
        return value.strip()

    return "".join(_decode_chunk(chunk, charset) for chunk, charset in chunks).strip()


def html_to_text(html: str) -> str:
    """Visible text, one line per block."""
    parser = _TextExtractor()

    try:
        parser.feed(html)
        parser.close()
        text = "".join(parser.pieces)
    except (AssertionError, ValueError):
        # Broken markup declarations: "<![foo".
        text = _TAG.sub(" ", html)

    return _LINE_BREAKS.sub("\n", _SPACES.sub(" ", text)).strip()


class _TextExtractor(HTMLParser):
    """Collect text outside script and style."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.pieces: list[str] = []
        self._hidden = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, Optional[str]]]) -> None:
        if tag in _HIDDEN_TAGS:
            self._hidden = True
        if tag in _BLOCK_TAGS:
            self.pieces.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in _HIDDEN_TAGS:
            self._hidden = False
        if tag in _BLOCK_TAGS:
            self.pieces.append("\n")

    def handle_data(self, data: str) -> None:
        if not self._hidden:
            self.pieces.append(data)


def _decode_chunk(chunk: bytes | str, charset: Optional[str]) -> str:
    if isinstance(chunk, str):
        return chunk

    if charset is not None:
        return decode_bytes(chunk, charset)

    # decode_header returns plain text next to encoded words in this codec.
    try:
        return _storable(chunk.decode("raw-unicode-escape"))
    except UnicodeDecodeError:
        # A literal "\u", as in "C:\users".
        return _storable(chunk.decode("latin-1"))


def _storable(text: str) -> str:
    """Drop NULs and lone surrogates: SQLite and JSON reject them."""
    return text.replace("\x00", "").encode(_UTF8, "replace").decode(_UTF8)
