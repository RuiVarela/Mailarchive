"""Query text to filter."""
import pytest

from mailarchive.services.search import parse_query
from mailarchive.types import MailFilter, MatchKind, Term

_JAN_31 = 1706659200  # 2024-01-31 00:00 UTC
_DAY = 86400


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("", MailFilter()),
        ("annual report", MailFilter(terms=(Term("annual"), Term("report")))),
        ('"annual report"', MailFilter(terms=(Term("annual report"),))),
        ('"annual rep', MailFilter(terms=(Term("annual rep"),))),
        ("inv*", MailFilter(terms=(Term("inv", MatchKind.PREFIX),))),
        ("From:ana to:bob", MailFilter(senders=("ana",), recipients=("bob",))),
        ('from:"Ana Silva"', MailFilter(senders=("Ana Silva",))),
        ("subject:inv*", MailFilter(subjects=(Term("inv", MatchKind.PREFIX),))),
        ('label:"a, b"', MailFilter(labels=("a, b",))),
        ("after:2024-01-31 before:2024/2/1", MailFilter(after=_JAN_31, before=_JAN_31 + _DAY)),
        ("after:2024-01-31 after:2024-01-30", MailFilter(after=_JAN_31)),
        ("has:attachment", MailFilter(needs_attachment=True)),
    ],
)
def test_operators(query: str, expected: MailFilter) -> None:
    assert parse_query(query) == expected


@pytest.mark.parametrize("query", ["http://x.com", "before:soon", "has:fun", "re:hello"])
def test_invalid_operator_is_text(query: str) -> None:
    assert parse_query(query) == MailFilter(terms=(Term(query),))


@pytest.mark.parametrize("query", ["from:", 'from:""', "!!! - *", '"', "🎉"])
def test_nothing_to_search(query: str) -> None:
    assert parse_query(query) == MailFilter()
