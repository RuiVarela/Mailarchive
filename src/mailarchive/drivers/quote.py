"""Find the quoted original in a reply, to show only the new part.

   Thanks!                           ← reply
   On Mon, Ana <ana@x.com> wrote:    ← cut here: the earliest marker
   > hello

Never raises: None when no quote is found, or nothing is left before it.
"""
import re
from html.parser import HTMLParser
from typing import Optional

from mailarchive.drivers.text import html_to_text

# "On Mon, 1 Jan 2024, Ana <ana@x.com> wrote:", maybe wrapped on two lines.
_ATTRIBUTION = re.compile(
    r"^(?:On|Em|Le|El|Am|Il|Op)\s[^\n]*(?:\n[^\n]*)?"
    r"\s(?:wrote|escreveu|a écrit|escribió|schrieb|ha scritto|schreef):[ \t]*$",
    re.MULTILINE,
)

_ORIGINAL_MESSAGE = re.compile(
    r"^-{3,}\s*(?:Original Message|Mensagem original|Message d'origine|Mensaje original"
    r"|Ursprüngliche Nachricht)\s*-{3,}",
    re.MULTILINE | re.IGNORECASE,
)

# Outlook: "From: …" then "Sent: …" within three lines, maybe after a "____" line.
_OUTLOOK_HEADER = re.compile(
    r"^(?:_{10,}[ \t]*\n)?(?:From|De|Von):[^\n]*\n(?:[^\n]*\n){0,2}?"
    r"(?:Sent|Date|Enviado|Data|Envoyé|Gesendet):",
    re.MULTILINE,
)

# "> …" lines up to the end; inline answers between them are not a quote.
_TRAILING_QUOTE = re.compile(r"^>.*(?:\n(?:>.*|[ \t]*))*\s*\Z", re.MULTILINE)

_TEXT_MARKERS = (_ATTRIBUTION, _ORIGINAL_MESSAGE, _OUTLOOK_HEADER, _TRAILING_QUOTE)

# Gmail, Thunderbird, Yahoo, Proton.
_QUOTE_CLASS_PREFIXES = ("gmail_quote", "moz-cite-prefix", "yahoo_quoted", "protonmail_quote")

# Outlook web and new Outlook.
_QUOTE_IDS = frozenset({"appendonsend", "divRplyFwdMsg", "mail-editor-reference-message-container"})

# Outlook desktop: the line above "From: …".
_OUTLOOK_BORDER = re.compile(r"border-top:\s*solid\s+#(?:B5C4DF|E1E1E1)", re.IGNORECASE)

_CITE = "cite"


def reply_text(text: str) -> Optional[str]:
    """Text before the quoted original."""
    starts = [match.start() for marker in _TEXT_MARKERS if (match := marker.search(text))]
    if not starts:
        return None

    reply = text[:min(starts)].rstrip()
    return reply or None


def reply_html(html: str) -> Optional[str]:
    """HTML before the quoted original. The browser closes open tags."""
    finder = _QuoteFinder()

    try:
        finder.feed(html)
        finder.close()
    except _QuoteFound:
        pass
    except (AssertionError, ValueError):
        return None

    if finder.position is None:
        return None

    reply = html[:_offset(html, finder.position)]
    return reply if html_to_text(reply) else None


class _QuoteFound(Exception):
    """Stops the parser: the rest of the email does not matter."""


class _QuoteFinder(HTMLParser):
    """Remember where the first quote container starts: (line, column)."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.position: Optional[tuple[int, int]] = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, Optional[str]]]) -> None:
        if _is_quote(tag, dict(attrs)):
            self.position = self.getpos()
            raise _QuoteFound


def _is_quote(tag: str, attrs: dict[str, Optional[str]]) -> bool:
    classes = (attrs.get("class") or "").split()
    if any(name.startswith(_QUOTE_CLASS_PREFIXES) for name in classes):
        return True

    # Also "x_divRplyFwdMsg": Outlook prefixes ids when quoting again.
    element_id = attrs.get("id") or ""
    if any(element_id == id_ or element_id.endswith(f"_{id_}") for id_ in _QUOTE_IDS):
        return True

    if tag == "blockquote" and attrs.get("type") == _CITE:
        return True

    return bool(_OUTLOOK_BORDER.search(attrs.get("style") or ""))


def _offset(html: str, position: tuple[int, int]) -> int:
    """HTMLParser position, 1-based line, to a string index."""
    line, column = position
    start = 0
    for _ in range(line - 1):
        start = html.index("\n", start) + 1
    return start + column
