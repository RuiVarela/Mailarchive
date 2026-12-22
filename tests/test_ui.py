"""Frontend in real Chrome, on a live server. Skipped without Playwright or Chrome."""
import socket
import threading
import time
from collections.abc import Generator
from pathlib import Path
from typing import TYPE_CHECKING, Any

import pytest
import uvicorn

from mailarchive.app import create_app
from mailarchive.config import Config
from mailarchive.services.search import _Operator
from mailarchive.storage import source
from tests.conftest import DEFAULT_USER, make_mail, make_mbox

# Static import for mypy; runtime skips when Playwright is absent.
if TYPE_CHECKING:
    import playwright.sync_api as playwright_api
else:
    playwright_api = pytest.importorskip("playwright.sync_api")

_HOST = "127.0.0.1"
_START_SECONDS = 10.0
_POLL_SECONDS = 0.02
_TIMEOUT_MS = 5000
_SETTLE_MS = 500  # Time for an unwanted request to show up.
_MIN_WIDTH_SHARE = 0.9  # Of the center pane, after padding.

_PHONE: "playwright_api.ViewportSize" = {"width": 390, "height": 800}
# Pixel 10: screen taller than the page, the rest is browser bars.
_PIXEL_SCREEN: "playwright_api.ViewportSize" = {"width": 360, "height": 808}
_SHORT_PHONE: "playwright_api.ViewportSize" = {"width": 360, "height": 500}
_SPY = "http://spy.test/"
_ROW = ".thread-row"
_FRAME = ".message-frame"

# Body endpoints, and the row of an email using each.
_BODY_TEXT = "text"
_BODY_HTML = "html"
_ROW_TEXT = {_BODY_TEXT: "text=Re: a", _BODY_HTML: "text=Mail 2"}


@pytest.fixture
def mail_dir(source_root: Path) -> Path:
    """Source folder of the default user."""
    return source_root / DEFAULT_USER


@pytest.fixture
def base_url(default_settings: dict[str, Any]) -> Generator[str, None, None]:
    """Serve the app in a background thread."""
    with socket.socket() as s:
        s.bind((_HOST, 0))
        port = s.getsockname()[1]

    app = create_app(Config(**default_settings))
    server = uvicorn.Server(uvicorn.Config(app, host=_HOST, port=port, log_level="error"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    deadline = time.monotonic() + _START_SECONDS
    while not server.started:
        assert time.monotonic() < deadline, "Server did not start"
        time.sleep(_POLL_SECONDS)

    yield f"http://{_HOST}:{port}"

    server.should_exit = True
    thread.join()


@pytest.fixture(scope="session")
def browser() -> Generator["playwright_api.Browser", None, None]:
    """One Chrome for all tests: launching it is the slow part."""
    with playwright_api.sync_playwright() as p:
        try:
            result = p.chromium.launch(channel="chrome")
        except playwright_api.Error:
            pytest.skip("Chrome not installed")

        yield result
        result.close()


@pytest.fixture
def page(
    browser: "playwright_api.Browser", base_url: str
) -> Generator["playwright_api.Page", None, None]:
    """Blank page, own storage. Any uncaught script error fails the test."""
    context = browser.new_context(base_url=base_url)
    result = context.new_page()
    result.set_default_timeout(_TIMEOUT_MS)
    errors: list[str] = []
    result.on("pageerror", lambda error: errors.append(str(error)))

    yield result
    context.close()
    assert errors == []


def _write(mail_dir: Path, *mails: bytes, name: str = "a.mbox") -> None:
    (mail_dir / name).write_bytes(make_mbox(*mails))


def _html(body: str, number: int = 1) -> bytes:
    return make_mail(number, body, Content_Type="text/html")


def _open_first(page: "playwright_api.Page") -> None:
    page.goto("/")
    page.click(_ROW)
    page.wait_for_selector(".message")


def _wait_rows(page: "playwright_api.Page", count: int) -> None:
    playwright_api.expect(page.locator(_ROW)).to_have_count(count, timeout=_TIMEOUT_MS)


def test_first_visit_imports(
    page: "playwright_api.Page", mail_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Progress page, then the list, without any action."""
    release = threading.Event()
    real = source.read_messages

    def slow(mailbox: Any) -> Any:
        release.wait(_START_SECONDS)
        yield from real(mailbox)

    monkeypatch.setattr(source, "read_messages", slow)
    _write(mail_dir, make_mail(1), make_mail(2))
    page.goto("/")
    page.wait_for_selector("text=Reading mail… 0%")

    release.set()
    _wait_rows(page, 2)


def test_failed_import_can_be_retried(page: "playwright_api.Page", mail_dir: Path) -> None:
    (mail_dir / "old.tgz").write_bytes(b"")
    page.goto("/")
    page.wait_for_selector("text=No .zip or .mbox files found")
    assert "old.tgz" in (page.text_content(".status-warnings") or "")

    _write(mail_dir, make_mail(1))
    page.click("text=Retry")
    _wait_rows(page, 1)


def test_search_survives_back(page: "playwright_api.Page", mail_dir: Path) -> None:
    _write(mail_dir, make_mail(1, "needle"), make_mail(2), make_mail(3))
    page.goto("/")
    _wait_rows(page, 3)

    page.fill(".search-input-field", "needle")
    _wait_rows(page, 1)
    page.click(_ROW)
    page.wait_for_selector(".message-text >> text=needle")

    page.click(".thread-back")
    _wait_rows(page, 1)
    assert page.input_value(".search-input-field") == "needle"

    page.click(".search-input-clear")
    _wait_rows(page, 3)


def test_search_help(page: "playwright_api.Page", mail_dir: Path) -> None:
    """Shows the user and every operator; Escape closes it."""
    _write(mail_dir, make_mail(1))
    page.goto("/")
    _wait_rows(page, 1)
    panel = page.locator(".search-help")
    assert panel.is_hidden()

    page.click(".search-help-button")
    playwright_api.expect(panel).to_be_visible()
    text = panel.text_content() or ""
    assert [operator for operator in _Operator if f"{operator}:" not in text] == []
    assert DEFAULT_USER in (page.text_content(".search-help-user") or "")

    page.keyboard.press("Escape")
    playwright_api.expect(panel).to_be_hidden()


def test_phone_search_help_fits(
    browser: "playwright_api.Browser", base_url: str, mail_dir: Path
) -> None:
    """Short phone screen: panel inside the viewport, Close reachable.

    Emulation has no browser bars, so this cannot catch vh vs dvh.
    """
    _write(mail_dir, make_mail(1))
    context = browser.new_context(
        base_url=base_url, viewport=_SHORT_PHONE, screen=_PIXEL_SCREEN,
        is_mobile=True, has_touch=True, device_scale_factor=3,
    )
    page = context.new_page()
    page.goto("/")
    _wait_rows(page, 1)
    page.tap(".search-help-button")

    box = page.locator(".search-help").bounding_box()
    assert box is not None
    assert box["y"] >= 0
    assert box["y"] + box["height"] <= _SHORT_PHONE["height"]

    page.tap(".search-help-actions >> text=Close")
    playwright_api.expect(page.locator(".search-help")).to_be_hidden()
    context.close()


def test_labels(page: "playwright_api.Page", mail_dir: Path) -> None:
    """Also one with characters special in URLs."""
    _write(mail_dir, make_mail(1, X_Gmail_Labels="Work/50% #1"), make_mail(2))
    page.goto("/")
    page.click("text=Work/50% #1")
    _wait_rows(page, 1)
    assert "Work/50% #1" in (page.text_content(".label-link[aria-current]") or "")

    page.reload()
    _wait_rows(page, 1)


def test_label_change_keeps_page(page: "playwright_api.Page", mail_dir: Path) -> None:
    """Only the list changes: same sidebar, same scroll, also after a conversation."""
    _write(
        mail_dir, *(make_mail(n, X_Gmail_Labels=f"L{n:02}") for n in range(60)),
        make_mail(60, X_Gmail_Labels="L58"),
    )
    page.goto("/")
    page.wait_for_selector(_ROW)

    page.evaluate("document.querySelector('.labels').dataset.same = 'yes'")
    page.locator(".label-link", has_text="L58").scroll_into_view_if_needed()
    top = page.evaluate("document.querySelector('.labels').scrollTop")
    assert top > 0

    page.fill(".search-input-field", "nothing")
    _wait_rows(page, 0)
    page.locator(".label-link", has_text="L58").click()
    _wait_rows(page, 2)
    assert page.get_attribute(".labels", "data-same") == "yes"
    assert page.evaluate("document.querySelector('.labels').scrollTop") == top
    assert "L58" in (page.text_content(".label-link[aria-current]") or "")
    assert page.input_value(".search-input-field") == ""
    assert page.get_attribute(".search-input-field", "placeholder") == "Search L58"

    # The browser's "back" too, with the search of that list.
    page.go_back()
    _wait_rows(page, 0)
    assert page.input_value(".search-input-field") == "nothing"
    page.go_forward()
    _wait_rows(page, 2)

    page.locator(_ROW).first.click()
    page.click(".thread-back")
    _wait_rows(page, 2)
    assert page.evaluate("document.querySelector('.labels').scrollTop") == top


def test_late_answer_is_dropped(page: "playwright_api.Page", mail_dir: Path) -> None:
    """Two quick clicks: the first label's slow answer must not show."""
    _write(mail_dir, make_mail(1, X_Gmail_Labels="Slow"), make_mail(2, X_Gmail_Labels="Fast"))
    page.goto("/")
    _wait_rows(page, 2)

    def delay(route: "playwright_api.Route") -> None:
        page.wait_for_timeout(_SETTLE_MS)
        route.continue_()

    page.route("**/api/threads?*label=Slow*", delay)
    page.click("text=Slow")
    page.click("text=Fast")
    _wait_rows(page, 1)
    page.wait_for_timeout(2 * _SETTLE_MS)
    assert "Mail 2" in (page.text_content(_ROW) or "")


def test_list_starts_at_top(page: "playwright_api.Page", mail_dir: Path) -> None:
    """A label opened for the first time does not inherit the scroll."""
    _write(mail_dir, *(make_mail(n, X_Gmail_Labels="Work") for n in range(45)))
    page.goto("/")
    _wait_rows(page, 45)
    page.evaluate("document.querySelector('.section').scrollTop = 300")

    page.click("text=Work")
    page.wait_for_function("() => document.querySelector('.section').scrollTop === 0")
    page.go_back()
    page.wait_for_function("() => document.querySelector('.section').scrollTop === 300")


def test_sidebar_groups(page: "playwright_api.Page", mail_dir: Path) -> None:
    """Gmail's sections above the "Labels" title, the user's below."""
    _write(mail_dir, make_mail(1, X_Gmail_Labels="Abc,Sent,Inbox"))
    page.goto("/")
    _wait_rows(page, 1)

    names = page.locator(".label-link > span:first-child, .labels-title").all_text_contents()
    assert names == ["All mail", "Inbox", "Sent", "Labels", "Abc"]


def test_infinite_list(page: "playwright_api.Page", mail_dir: Path) -> None:
    """Scrolling loads everything once; "back" returns to the same place."""
    _write(mail_dir, *(make_mail(n) for n in range(120)))
    page.goto("/")
    page.wait_for_selector(_ROW)

    for _ in range(3):
        page.evaluate("document.querySelector('.section').scrollTop = 1e6")
        page.wait_for_timeout(_SETTLE_MS)
    _wait_rows(page, 120)

    top = page.evaluate("document.querySelector('.section').scrollTop")
    page.locator(_ROW).last.click()
    page.wait_for_selector(".message")
    page.go_back()
    _wait_rows(page, 120)
    page.wait_for_function(f"() => document.querySelector('.section').scrollTop === {top}")


def test_conversation(page: "playwright_api.Page", mail_dir: Path) -> None:
    """Last email open, others on click. Markup in text mail stays text."""
    evil = "<img src=x onerror=alert(1)>"
    _write(
        mail_dir,
        make_mail(1, "first body", X_GM_THRID="7", Subject=evil, Date="01 Jan 2024 10:00:00 +0000"),
        make_mail(2, f"see https://x.com/a. {evil}", X_GM_THRID="7", Date="02 Jan 2024 10:00:00 +0000"),
    )
    _open_first(page)

    assert page.text_content(".thread-title") == evil
    playwright_api.expect(page.locator(".message-text")).to_contain_text(evil)
    assert page.get_attribute(".message-text a", "href") == "https://x.com/a"
    assert page.locator(".message-text").count() == 1

    page.locator(".message-header").first.click()
    playwright_api.expect(page.locator(".message-text").first).to_contain_text("first body")


def test_header_text_selectable(page: "playwright_api.Page", mail_dir: Path) -> None:
    """Dragging selects text and keeps the email open; keys still toggle."""
    _write(mail_dir, make_mail(1, "body", To="bob@x.com"))
    _open_first(page)
    text = page.locator(".message-text")

    box = page.locator(".message-details").bounding_box()
    assert box
    y = box["y"] + box["height"] / 2
    page.mouse.move(box["x"] + 1, y)
    page.mouse.down()
    page.mouse.move(box["x"] + box["width"] - 1, y, steps=5)
    page.mouse.up()
    assert "bob@x.com" in page.evaluate("getSelection().toString()")
    playwright_api.expect(text).to_be_visible()

    page.focus(".message-header")
    page.keyboard.press("Enter")
    playwright_api.expect(text).to_be_hidden()
    page.keyboard.press(" ")
    playwright_api.expect(text).to_be_visible()


def test_recipients(page: "playwright_api.Page", mail_dir: Path) -> None:
    """Open email lists To, Cc and Bcc."""
    _write(mail_dir, make_mail(1, To="bob@x.com", Cc="eve@x.com", Bcc="ze@x.com"))
    _open_first(page)
    playwright_api.expect(page.locator(".message-details")).to_have_text(
        "To: bob@x.com · Cc: eve@x.com · Bcc: ze@x.com"
    )


def test_reply_hides_quote(page: "playwright_api.Page", mail_dir: Path) -> None:
    """Text and HTML: reply only, until "Show complete message"."""
    _write(
        mail_dir,
        make_mail(1, "Thanks!\n\nOn Mon, Ana wrote:\n> hello", Subject="Re: a"),
        _html('<p>Merci!</p><div class="gmail_quote">bonjour</div>', 2),
        name="b.mbox",
    )
    page.goto("/")
    _wait_rows(page, 2)

    page.click("text=Re: a")
    text = page.locator(".message-text")
    playwright_api.expect(text).to_have_text("Thanks!")
    page.click(".message-show-all")
    playwright_api.expect(page.locator(".message-show-all")).to_have_count(0)
    playwright_api.expect(text).to_contain_text("hello")

    page.go_back()
    page.click("text=Mail 2")
    frame = page.frame_locator(_FRAME)
    playwright_api.expect(frame.locator("body")).to_contain_text("Merci!")
    assert "bonjour" not in (frame.locator("body").text_content() or "")
    page.click(".message-show-all")
    playwright_api.expect(page.locator(".message-show-all")).to_have_count(0)
    playwright_api.expect(page.frame_locator(_FRAME).locator("body")).to_contain_text("bonjour")


@pytest.mark.parametrize("body", [_BODY_TEXT, _BODY_HTML])
def test_opens_when_loaded(page: "playwright_api.Page", mail_dir: Path, body: str) -> None:
    """Body and header stay shut until the email arrives: no flicker.

    Header shows it is loading by its color.
    """
    many = ", ".join(f"person{n}@x.com" for n in range(30))  # Wraps when open.
    _write(
        mail_dir,
        make_mail(1, "Thanks!\n\nOn Mon, Ana wrote:\n> hello", Subject="Re: a", To=many),
        make_mail(2, '<p>Merci!</p><div class="gmail_quote">bonjour</div>', Content_Type="text/html", To=many),
    )
    page.goto("/")
    _wait_rows(page, 2)

    held: list["playwright_api.Route"] = []
    page.route(f"**/api/messages/*/{body}?*", held.append)
    page.click(_ROW_TEXT[body])
    page.wait_for_function("() => document.querySelector('.message-show-all')")
    page.mouse.move(0, 0)  # Hover has its own color.
    page.wait_for_timeout(_SETTLE_MS)
    assert held
    assert page.locator(".message-show-all").is_hidden()
    loading = _header_look(page)

    for route in held:
        route.continue_()
    playwright_api.expect(page.locator(".message-show-all")).to_be_visible()
    loaded = _header_look(page)
    assert loading["height"] < loaded["height"]
    assert loading["color"] != loaded["color"]
    assert "To:" not in loading["details"]


@pytest.mark.parametrize("body", [_BODY_TEXT, _BODY_HTML])
def test_show_all_keeps_reply(page: "playwright_api.Page", mail_dir: Path, body: str) -> None:
    """Reply stays until the complete message arrives: no blank in between."""
    _write(
        mail_dir,
        make_mail(1, "Thanks!\n\nOn Mon, Ana wrote:\n> hello", Subject="Re: a"),
        _html('<p>Thanks!</p><div class="gmail_quote">hello</div>', 2),
    )
    page.goto("/")
    _wait_rows(page, 2)
    page.click(_ROW_TEXT[body])
    playwright_api.expect(page.locator(".message-show-all")).to_be_visible()

    held: list["playwright_api.Route"] = []
    page.route(f"**/api/messages/*/{body}?view=full", held.append)
    page.click(".message-show-all")
    page.wait_for_timeout(_SETTLE_MS)
    assert held
    assert _shown_text(page) == ["Thanks!"]

    for route in held:
        route.continue_()
    playwright_api.expect(page.locator(".message-show-all")).to_have_count(0)
    shown = _shown_text(page)
    assert len(shown) == 1
    assert "hello" in shown[0]


def _shown_text(page: "playwright_api.Page") -> list[str]:
    """Visible text of each body view, text or email frame."""
    return page.evaluate(f"""() => [...document.querySelectorAll('.message-text, {_FRAME}')]
        .filter((el) => el.checkVisibility({{ visibilityProperty: true }}) && el.offsetHeight > 0)
        .map((el) => (el.contentDocument?.body ?? el).innerText.trim())""")


def test_thread_swaps_when_ready(page: "playwright_api.Page", mail_dir: Path) -> None:
    """Old view stays until the new thread's open email arrives: no flicker."""
    _write(mail_dir, make_mail(1, "aaa", Subject="Alpha"), make_mail(2, "bbb", Subject="Beta"))
    page.goto("/")
    _wait_rows(page, 2)
    page.click("text=Alpha")
    playwright_api.expect(page.locator(".message-text")).to_have_text("aaa")
    alpha = page.evaluate("location.hash")

    held: list["playwright_api.Route"] = []
    page.route("**/api/messages/*/text?*", held.append)
    page.go_back()
    page.click("text=Beta")
    page.wait_for_function("() => [...document.querySelectorAll('.thread-title')].some((el) => el.textContent === 'Beta')")
    page.wait_for_timeout(_SETTLE_MS)
    assert held
    playwright_api.expect(page.locator(_ROW).first).to_be_visible()
    playwright_api.expect(page.locator(".thread-title")).to_be_hidden()

    # Thread to thread: Alpha stays meanwhile.
    for route in held:
        route.continue_()
    playwright_api.expect(page.locator(".thread-title:visible")).to_have_text("Beta")
    held.clear()
    page.evaluate(f"location.hash = '{alpha}'")
    page.wait_for_function("() => [...document.querySelectorAll('.thread-title')].some((el) => el.textContent === 'Alpha')")
    page.wait_for_timeout(_SETTLE_MS)
    assert held
    playwright_api.expect(page.locator(".thread-title:visible")).to_have_text("Beta")

    for route in held:
        route.continue_()
    playwright_api.expect(page.locator(".thread-title:visible")).to_have_text("Alpha")
    playwright_api.expect(page.locator(".thread-title")).to_have_count(1)


def test_label_from_thread(page: "playwright_api.Page", mail_dir: Path) -> None:
    """Thread stays until the label's rows arrive: the old list never flashes."""
    _write(mail_dir, make_mail(1, "aaa", Subject="Alpha"), make_mail(2, X_Gmail_Labels="Work"))
    page.goto("/")
    _wait_rows(page, 2)
    page.click("text=Alpha")
    playwright_api.expect(page.locator(".message-text")).to_have_text("aaa")

    held: list["playwright_api.Route"] = []
    page.route("**/api/threads?*label=Work*", held.append)
    page.click(".labels >> text=Work")
    page.wait_for_timeout(_SETTLE_MS)
    assert held
    playwright_api.expect(page.locator(".thread-title")).to_be_visible()
    playwright_api.expect(page.locator(_ROW).first).to_be_hidden()

    for route in held:
        route.continue_()
    _wait_rows(page, 1)
    playwright_api.expect(page.locator(_ROW)).to_be_visible()
    playwright_api.expect(page.locator(".thread-title")).to_have_count(0)


def _header_look(page: "playwright_api.Page") -> dict[str, Any]:
    return page.evaluate("""() => {
        const header = document.querySelector('.message-header');
        return {
            height: header.offsetHeight,
            color: getComputedStyle(header).backgroundColor,
            details: header.textContent,
        };
    }""")


def test_conversation_in_center(page: "playwright_api.Page", mail_dir: Path) -> None:
    """Toolbar and labels stay, also on a direct link; searching goes back to the list."""
    _write(mail_dir, make_mail(1, "needle"), make_mail(2))
    _open_first(page)
    playwright_api.expect(page.locator(".labels")).to_be_visible()
    playwright_api.expect(page.locator(".search-input-field")).to_be_visible()

    page.reload()
    page.wait_for_selector(".message")
    playwright_api.expect(page.locator(".labels")).to_be_visible()

    page.fill(".search-input-field", "needle")
    _wait_rows(page, 1)
    assert page.locator(".message").count() == 0


def test_conversation_full_width(page: "playwright_api.Page", mail_dir: Path) -> None:
    """Emails use the center pane's width, whatever the screen."""
    page.set_viewport_size({"width": 2400, "height": 800})
    _write(mail_dir, make_mail(1))
    _open_first(page)

    pane = page.locator(".section").bounding_box()
    message = page.locator(".message").bounding_box()
    assert pane and message
    assert message["width"] > pane["width"] * _MIN_WIDTH_SHARE


def test_email_default_font(page: "playwright_api.Page", mail_dir: Path) -> None:
    """Sans-serif, not the browser's Times; the email's own font wins."""
    _write(mail_dir, _html("<p id=a>plain</p><p id=b style='font-family: serif'>own</p>"))
    _open_first(page)
    frame = page.frame_locator(_FRAME)

    font = frame.locator("#a").evaluate("el => getComputedStyle(el).fontFamily")
    assert "sans-serif" in font
    own = frame.locator("#b").evaluate("el => getComputedStyle(el).fontFamily")
    assert own == "serif"


def test_email_scripts_do_not_run(page: "playwright_api.Page", mail_dir: Path) -> None:
    _write(mail_dir, _html(
        "<p id=p>hi</p><script>document.getElementById('p').textContent = 'ran'</script>"
        "<img src=x onerror=\"document.getElementById('p').textContent = 'ran'\">"
    ))
    _open_first(page)
    page.wait_for_timeout(_SETTLE_MS)
    assert page.frame_locator(_FRAME).locator("#p").text_content() == "hi"


def test_only_remote_images_load(page: "playwright_api.Page", mail_dir: Path) -> None:
    """Not style sheets or frames."""
    requests: list[str] = []

    def answer(route: "playwright_api.Route") -> None:
        requests.append(route.request.url)
        route.fulfill(body="<svg xmlns='http://www.w3.org/2000/svg'/>", content_type="image/svg+xml")

    page.route(f"{_SPY}**", answer)
    _write(mail_dir, _html(
        f'<img src="{_SPY}img"><p style="background: url({_SPY}css)">x</p>'
        f'<link rel="stylesheet" href="{_SPY}sheet"><iframe src="{_SPY}frame"></iframe>'
    ))
    _open_first(page)
    page.wait_for_timeout(_SETTLE_MS)
    assert sorted(requests) == [f"{_SPY}css", f"{_SPY}img"]


def test_email_has_no_inner_scroll(page: "playwright_api.Page", mail_dir: Path) -> None:
    """Iframe as tall as its content, also after a resize."""
    _write(mail_dir, _html("<p>" + "word " * 3000 + "</p>"))
    _open_first(page)

    fits = f"""() => {{
        const frame = document.querySelector('{_FRAME}');
        const height = frame.contentDocument.documentElement.scrollHeight;
        return height > 500 && Math.abs(frame.clientHeight - height) < 2;
    }}"""
    page.wait_for_function(fits)
    page.set_viewport_size(_PHONE)
    page.wait_for_function(fits)


def test_email_full_height_no_scroll(page: "playwright_api.Page", mail_dir: Path) -> None:
    """Body at 100% height plus margins: taller than any frame."""
    _write(mail_dir, _html('<html style="height: 100%"><body style="height: 100%"><div style="height: 1000px"></div></body></html>'))
    page.set_viewport_size(_PHONE)
    _open_first(page)
    page.wait_for_function(f"() => document.querySelector('{_FRAME}').clientHeight > 1000")

    page.hover(_FRAME)
    page.mouse.wheel(0, 100)
    page.wait_for_timeout(_SETTLE_MS)
    assert page.evaluate(f"document.querySelector('{_FRAME}').contentWindow.scrollY") == 0


def test_links_open_a_new_tab(page: "playwright_api.Page", mail_dir: Path) -> None:
    page.context.route(f"{_SPY}**", lambda route: route.fulfill(body="ok"))
    _write(mail_dir, _html(f'<a href="{_SPY}page">link</a>'))
    _open_first(page)

    with page.expect_popup() as popup:
        page.frame_locator(_FRAME).locator("a").click()
    popup.value.wait_for_load_state()
    assert popup.value.url == f"{_SPY}page"
    assert popup.value.evaluate("document.referrer") == ""


def test_attachment_download(page: "playwright_api.Page", mail_dir: Path) -> None:
    _write(mail_dir, make_mail(1, "data", Content_Type='application/pdf; name="=?utf-8?Q?mar=C3=A7o?=.pdf"'))
    _open_first(page)

    with page.expect_download() as download:
        page.click(".attachment")
    assert download.value.suggested_filename == "março.pdf"
    assert Path(download.value.path()).read_bytes() == b"data\n"


def test_new_files_offer_update(page: "playwright_api.Page", mail_dir: Path) -> None:
    _write(mail_dir, make_mail(1))
    page.goto("/")
    _wait_rows(page, 1)

    _write(mail_dir, make_mail(2), name="b.mbox")
    page.reload()
    page.click("text=Update")
    _wait_rows(page, 2)
    assert page.locator(".status-banner").is_hidden()


def test_reindex_from_help(page: "playwright_api.Page", mail_dir: Path) -> None:
    """Rebuilds without changed files; the panel closes."""
    _write(mail_dir, make_mail(1))
    page.goto("/")
    _wait_rows(page, 1)

    # No reload: "Update" is not offered.
    _write(mail_dir, make_mail(1), make_mail(2))
    page.click(".search-help-button")
    page.click(".search-help-reindex")
    playwright_api.expect(page.locator(".search-help")).to_be_hidden()
    _wait_rows(page, 2)


def test_warnings_stay_dismissed(page: "playwright_api.Page", mail_dir: Path) -> None:
    _write(mail_dir, make_mail(1))
    (mail_dir / "old.tgz").write_bytes(b"")
    page.goto("/")
    page.click("text=Dismiss")

    page.reload()
    _wait_rows(page, 1)
    page.wait_for_timeout(_SETTLE_MS)
    assert page.locator(".status-banner").is_hidden()


def test_phone_labels(page: "playwright_api.Page", mail_dir: Path) -> None:
    _write(mail_dir, make_mail(1, X_Gmail_Labels="Work"))
    page.set_viewport_size(_PHONE)
    page.goto("/")
    _wait_rows(page, 1)
    assert page.locator(".labels").is_hidden()

    page.click(".labels-toggle")
    page.click("text=Work")
    playwright_api.expect(page.locator(".labels")).to_be_hidden()
    _wait_rows(page, 1)
