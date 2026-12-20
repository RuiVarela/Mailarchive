"""Quoted original detection."""
import time

import pytest

from mailarchive.drivers.quote import html_cut, is_forward, text_cut

_FAST_SECONDS = 0.05


@pytest.mark.parametrize("text", [
    "Thanks!\n\nOn Mon, 1 Jan 2024 at 10:00, Ana <ana@x.com> wrote:\n> hello\n> there\n",
    "Thanks!\n\nOn Mon, 1 Jan 2024 at 10:00, Ana Silva\n<ana@x.com> wrote:\n> hello\n",
    "Thanks!\n\nEm seg., 1 de jan. de 2024 às 10:00, Ana escreveu:\n> olá\n",
    "Thanks!\n\n-----Original Message-----\nFrom: Ana\nSent: Monday\n\nhello\n",
    "Thanks!\n\n________________________________\nFrom: Ana <ana@x.com>\nSent: Monday\nTo: Bob\n\nhello\n",
    "Thanks!\n\n> hello\n> there\n",
])
def test_text_quote(text: str) -> None:
    cut = text_cut(text)
    assert cut is not None and text[:cut].rstrip() == "Thanks!"


@pytest.mark.parametrize("text", [
    "Just text.\nFrom: here to there\n",
    "> my reply is inline\nyes\n> next\nno\n",
    "On Mon, Ana wrote:\n> hello\n",  # Nothing left: show it all.
])
def test_text_without_quote(text: str) -> None:
    assert text_cut(text) is None


@pytest.mark.parametrize("quote", [
    '<div class="gmail_quote"><div class="gmail_attr">On Mon, Ana wrote:</div>',
    '<blockquote type="cite">hello</blockquote>',
    '<div class="moz-cite-prefix">On Mon, Ana wrote:</div><blockquote type="cite">x</blockquote>',
    '<div id="appendonsend"></div><hr><div id="divRplyFwdMsg">From: Ana</div>',
    "<div style='border:none;border-top:solid #E1E1E1 1.0pt;padding:3.0pt 0cm 0cm 0cm'>From: Ana</div>",
    '<div class="yahoo_quoted">hello</div>',
    '<blockquote class="protonmail_quote">hello</blockquote>',
])
def test_html_quote(quote: str) -> None:
    reply = '<html><body><div dir="ltr">Thanks!</div>\n'
    html = f"{reply}{quote}</body></html>"
    assert html[:html_cut(html) or 0] == reply


@pytest.mark.parametrize("html", [
    "<p>Thanks!</p><blockquote>A citation.</blockquote>",
    '<div class="gmail_quote">Only the original</div>',
    "<p>Broken <![foo",
])
def test_html_without_quote(html: str) -> None:
    assert html_cut(html) is None


@pytest.mark.parametrize(("subject", "expected"), [
    ("Fwd: x", True), ("FW: x", True), ("Enc: x", True), ("Re: x", False), ("Fwd x", False),
])
def test_forward(subject: str, expected: bool) -> None:
    assert is_forward(subject) == expected


def test_many_quote_lines_are_fast() -> None:
    """Long quoted blocks followed by text: linear time, not backtracking."""
    text = "Hi\n" + "> a\n\n" * 3000 + "end\n"
    start = time.perf_counter()
    assert text_cut(text) is None
    assert time.perf_counter() - start < _FAST_SECONDS
