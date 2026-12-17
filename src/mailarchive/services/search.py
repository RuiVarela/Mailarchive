"""Turn query text into a MailFilter.

    from:ana "annual report" inv* after:2024-01-31
       │            │          │          └─ after
       │            └──────────┴─ terms
       └─ senders

Never fails: what is not a valid operator is searched as text.
"""
import re
from dataclasses import replace
from datetime import datetime, timezone
from enum import StrEnum
from typing import Optional

from mailarchive.types import MailFilter, MatchKind, Term

# from:ana | from:"Ana Silva" | "two words" | word. A missing end quote is fine.
_TOKEN = re.compile(r'(?:(?P<operator>[a-z]+):)?(?:"(?P<quoted>[^"]*)"?|(?P<word>\S+))', re.IGNORECASE)

_PREFIX_MARK = "*"
_OPERATOR_MARK = ":"
_DATE_FORMAT = "%Y-%m-%d"


class _Operator(StrEnum):
    FROM = "from"
    TO = "to"
    SUBJECT = "subject"
    LABEL = "label"
    BEFORE = "before"
    AFTER = "after"
    HAS = "has"


_OPERATORS = frozenset(_Operator)
_HAS_ATTACHMENT = "attachment"


def parse_query(text: str) -> MailFilter:
    """E.g. 'from:ana report' → senders=("ana",), terms=(Term("report"),)"""
    result = MailFilter()

    for match in _TOKEN.finditer(text):
        if _is_unfinished(match):
            continue

        # Not an operator, e.g. "http://x": search the whole token.
        result = _apply(result, match) or _add_text(result, match)

    return result


def _is_unfinished(match: re.Match[str]) -> bool:
    """"from:" without a value, as while typing."""
    word = match["word"] or ""
    return word.endswith(_OPERATOR_MARK) and word[:-1].lower() in _OPERATORS


def _apply(current: MailFilter, match: re.Match[str]) -> Optional[MailFilter]:
    """Add an operator's condition; None if it is not a valid one."""
    operator = (match["operator"] or "").lower()
    value = (match["quoted"] or match["word"] or "").strip()

    if operator not in _OPERATORS:
        return None
    if not value:
        return current

    match operator:
        case _Operator.FROM:
            return replace(current, senders=(*current.senders, value.rstrip(_PREFIX_MARK)))
        case _Operator.TO:
            return replace(current, recipients=(*current.recipients, value.rstrip(_PREFIX_MARK)))
        case _Operator.LABEL:
            return replace(current, labels=(*current.labels, value))
        case _Operator.SUBJECT:
            return replace(current, subjects=(*current.subjects, *_terms(value)))
        case _Operator.HAS:
            is_known = value.lower() == _HAS_ATTACHMENT
            return replace(current, needs_attachment=True) if is_known else None

    day = _parse_day(value)
    if day is None:
        return None

    # Repeated: the narrowest wins.
    if operator == _Operator.AFTER:
        return replace(current, after=day if current.after is None else max(day, current.after))
    return replace(current, before=day if current.before is None else min(day, current.before))


def _add_text(current: MailFilter, match: re.Match[str]) -> MailFilter:
    is_phrase = match["operator"] is None and match["quoted"] is not None
    text = match["quoted"] if is_phrase else match.group()
    return replace(current, terms=(*current.terms, *_terms(text)))


def _terms(text: str) -> tuple[Term, ...]:
    """One term; none for pure punctuation, which the index does not hold."""
    if not any(char.isalnum() for char in text):
        return ()

    if text.endswith(_PREFIX_MARK):
        return (Term(text.rstrip(_PREFIX_MARK), MatchKind.PREFIX),)
    return (Term(text),)


def _parse_day(value: str) -> Optional[int]:
    """"2024-01-31" or "2024/1/31" → midnight UTC."""
    try:
        day = datetime.strptime(value.replace("/", "-"), _DATE_FORMAT)
    except ValueError:
        return None
    return int(day.replace(tzinfo=timezone.utc).timestamp())
