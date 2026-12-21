"""Labels, conversations, emails."""
from collections.abc import Iterator
from contextlib import contextmanager
from http import HTTPStatus
from typing import Annotated, Optional
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Query, Response
from fastapi.responses import HTMLResponse, PlainTextResponse

from mailarchive.routes.user import CurrentUser
from mailarchive.services import mail
from mailarchive.types import BodyView, LabelDict, ThreadDict, ThreadPageDict

router = APIRouter(prefix="/api", tags=["mail"])

_MAX_QUERY_CHARS = 500

_ERROR_STATUS: dict[type[Exception], HTTPStatus] = {
    mail.NoIndexError: HTTPStatus.CONFLICT,
    mail.NotFoundError: HTTPStatus.NOT_FOUND,
    mail.InvalidCursorError: HTTPStatus.BAD_REQUEST,
}

_NO_SNIFF = {"X-Content-Type-Options": "nosniff"}

# Without allow-scripts nothing runs, so allow-same-origin is safe: it lets
# the page measure the iframe. Keep equal to the iframe's sandbox attribute.
_CSP = (
    "sandbox allow-same-origin allow-popups allow-popups-to-escape-sandbox;"
    " default-src 'none'; style-src 'unsafe-inline'; form-action 'none'; base-uri 'none';"
    " frame-ancestors 'self'; img-src data: http: https:"
)

# Never the email's own type: the browser must not render it.
_DOWNLOAD_TYPE = "application/octet-stream"


@contextmanager
def _http_errors() -> Iterator[None]:
    """Service errors to HTTP statuses."""
    try:
        yield
    except tuple(_ERROR_STATUS) as e:
        raise HTTPException(_ERROR_STATUS[type(e)], str(e)) from e


@router.get("/labels")
def get_labels(user: CurrentUser) -> list[LabelDict]:
    """Labels and conversation counts."""
    with _http_errors():
        return mail.list_labels(user)


@router.get("/threads")
def get_threads(
    user: CurrentUser,
    q: Annotated[str, Query(max_length=_MAX_QUERY_CHARS)] = "",
    label: Optional[str] = None,
    cursor: Optional[str] = None,
) -> ThreadPageDict:
    """Search, or browse when q is empty."""
    with _http_errors():
        return mail.list_threads(user, q, label, cursor)


@router.get("/threads/{key}")
def get_thread(user: CurrentUser, key: str) -> ThreadDict:
    """One conversation."""
    with _http_errors():
        return mail.get_thread(user, key)


@router.get("/messages/{key}/text")
def get_text(user: CurrentUser, key: str, view: BodyView = BodyView.FULL) -> PlainTextResponse:
    """Email text; the page shows it as text only."""
    with _http_errors():
        text = mail.get_text(user, key, view)

    return PlainTextResponse(text, headers=_NO_SNIFF)


@router.get("/messages/{key}/html")
def get_html(user: CurrentUser, key: str, view: BodyView = BodyView.FULL) -> HTMLResponse:
    """Email HTML, locked down for an iframe."""
    with _http_errors():
        html = mail.get_html(user, key, view)

    return HTMLResponse(html, headers={
        "Content-Security-Policy": _CSP,
        "Referrer-Policy": "no-referrer",
        "X-DNS-Prefetch-Control": "off",  # Would tell the sender's DNS.
        **_NO_SNIFF,
    })


@router.get("/messages/{key}/attachments/{number}")
def get_attachment(user: CurrentUser, key: str, number: int) -> Response:
    """Download; never displayed."""
    with _http_errors():
        item = mail.get_attachment(user, key, number)

    return Response(item.data, media_type=_DOWNLOAD_TYPE, headers={
        "Content-Disposition": f"attachment; filename*=UTF-8''{quote(item.name, safe='')}",
        **_NO_SNIFF,
    })
