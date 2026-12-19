import io
import json
from unittest.mock import Mock

import pytest

import oop_browser
from fetcher import FetchError, Fetcher
from oop_browser import OopBrowserError, OopBrowserTransientError, OopFetcher


BOOK_URL = "https://www.oop.tw/abooka/a33689972a/"
CHAPTER_URL = "https://www.oop.tw/areada/a33689972a/a438053a.html"


@pytest.mark.parametrize("status", [200, 403])
def test_oop_waiting_page_reuses_browser_for_chapters(monkeypatch, status):
    server = Mock(return_value=(
        "<title>請稍候…</title>"
        "<script src='/cdn-cgi/challenge-platform/example.js'></script>"
    ))
    notices = Mock()
    fetcher = OopFetcher(on_browser=notices)
    if status == 403:
        fetcher.last_response_headers = {"cf-mitigated": "challenge"}
        server.side_effect = FetchError("HTTP 403")
    monkeypatch.setattr(Fetcher, "get", server)
    browser = Mock()
    monkeypatch.setattr(oop_browser, "ChromeCookieSession", lambda: browser)
    read_page = Mock(side_effect=["catalog", "chapter"])
    monkeypatch.setattr(fetcher, "_read_page", read_page)
    try:
        assert fetcher.get(BOOK_URL) == "catalog"
        assert fetcher.get(CHAPTER_URL) == "chapter"
        server.assert_called_once()
        notices.assert_called_once_with()
        browser.open.assert_called_once_with(BOOK_URL)
        assert [call.kwargs for call in read_page.call_args_list] == [
            {"navigate": False}, {"navigate": True},
        ]
    finally:
        fetcher.close()
    browser.close.assert_called_once_with()


def test_oop_regular_html_does_not_open_browser(monkeypatch):
    html = "<title>請稍候…</title><ul id='ul_all_chapters'></ul>"
    monkeypatch.setattr(Fetcher, "get", Mock(return_value=html))
    notices = Mock()
    fetcher = OopFetcher(on_browser=notices)
    try:
        assert fetcher.get(BOOK_URL) == html
        with pytest.raises(OopBrowserError, match="HTTPS 網域"):
            fetcher.get("https://example.org/areada/123/")
        notices.assert_not_called()
    finally:
        fetcher.close()


def test_oop_page_still_loading_is_not_read_as_a_complete_chapter(monkeypatch):
    def page(loading, html):
        return {"url": CHAPTER_URL, "title": "第1章", "loading": loading, "html": html}

    pages = iter([page(True, "前半"), page(True, "前半"), page(False, "前半後半")])

    class FakeSocket:
        def __enter__(self): return self
        def __exit__(self, *_args): pass
        def send(self, message): self.request = json.loads(message)

        def recv(self, timeout=None):
            result = {}
            if self.request["method"] == "Runtime.evaluate":
                result = {"result": {"value": next(pages)}}
            return json.dumps({"id": self.request["id"], "result": result})

    targets = [{"type": "page", "webSocketDebuggerUrl": "ws://127.0.0.1/page"}]
    monkeypatch.setattr(oop_browser.urllib.request, "urlopen",
                        lambda *_args, **_kwargs: io.BytesIO(json.dumps(targets).encode()))
    monkeypatch.setattr(oop_browser, "connect", lambda *_args, **_kwargs: FakeSocket())
    monkeypatch.setattr(oop_browser.time, "sleep", lambda _seconds: None)
    fetcher = OopFetcher(on_browser=Mock())
    fetcher.browser = Mock(port=1)
    try:
        assert fetcher.get(CHAPTER_URL) == "前半後半"
    finally:
        fetcher.close()


def test_oop_transient_browser_failure_is_retried_per_chapter(monkeypatch):
    # Regression (PR #27 review): OopBrowserError used to inherit RuntimeError
    # directly, bypassing fetch_parsed_chapter's FetchError retry handling, so
    # one transient browser failure aborted the whole book.
    import downloader_task
    from downloader_task import fetch_parsed_chapter
    from sites.base import Chapter, SiteAdapter

    monkeypatch.setattr(downloader_task.time, "sleep", lambda _seconds: None)

    class FlakyBrowserFetcher:
        def __init__(self):
            self.calls = 0

        def get(self, url, referer=None, retries=1):
            self.calls += 1
            if self.calls == 1:
                raise OopBrowserTransientError("無法讀取 oop.tw 的瀏覽器頁面：timed out")
            return "chapter page"

    class FakeAdapter(SiteAdapter):
        def chapter_source_url(self, html, url):
            return None

        def next_page_url(self, html, url):
            return None

        def parse_chapter(self, html, title=""):
            return "正文"

    fetcher = FlakyBrowserFetcher()
    content = fetch_parsed_chapter(
        fetcher, FakeAdapter(), Chapter("第1章", CHAPTER_URL), 3)

    assert content == "正文"
    assert fetcher.calls == 2
    assert issubclass(OopBrowserTransientError, FetchError)


def _chapter_fetch_setup(monkeypatch):
    import downloader_task
    from sites.base import Chapter, SiteAdapter

    waits = []
    monkeypatch.setattr(downloader_task.time, "sleep", waits.append)

    class FakeAdapter(SiteAdapter):
        def chapter_source_url(self, html, url):
            return None

        def next_page_url(self, html, url):
            return None

        def parse_chapter(self, html, title=""):
            return "正文"

    return downloader_task.fetch_parsed_chapter, FakeAdapter(), Chapter("第1章", CHAPTER_URL), waits


def test_oop_closed_browser_stops_at_once_instead_of_retrying(monkeypatch):
    # A browser whose control port is gone never comes back (OopFetcher does
    # not reopen it), so retrying every chapter would only waste time.
    fetch_parsed_chapter, adapter, chapter, waits = _chapter_fetch_setup(monkeypatch)

    def refused(*_args, **_kwargs):
        raise ConnectionRefusedError("connection refused")

    monkeypatch.setattr(oop_browser.urllib.request, "urlopen", refused)
    fetcher = OopFetcher(on_browser=Mock())
    fetcher.browser = Mock(port=1)
    calls = Mock(wraps=fetcher._read_page)
    monkeypatch.setattr(fetcher, "_read_page", calls)
    try:
        with pytest.raises(OopBrowserError, match="已關閉或無法連線") as caught:
            fetch_parsed_chapter(fetcher, adapter, chapter, 5)
    finally:
        fetcher.close()
    assert not isinstance(caught.value, FetchError)
    assert calls.call_count == 1
    assert waits == []


def _fake_browser(monkeypatch, *, page=None, navigation=None):
    class FakeSocket:
        def __enter__(self): return self
        def __exit__(self, *_args): pass
        def send(self, message): self.request = json.loads(message)

        def recv(self, timeout=None):
            if self.request["method"] == "Page.navigate":
                result = navigation or {}
            else:
                result = {"result": {"value": page}}
            return json.dumps({"id": self.request["id"], "result": result})

    targets = [{"type": "page", "webSocketDebuggerUrl": "ws://127.0.0.1/page"}]
    monkeypatch.setattr(oop_browser.urllib.request, "urlopen",
                        lambda *_args, **_kwargs: io.BytesIO(json.dumps(targets).encode()))
    monkeypatch.setattr(oop_browser, "connect", lambda *_args, **_kwargs: FakeSocket())
    monkeypatch.setattr(oop_browser.time, "sleep", lambda _seconds: None)
    clock = iter(range(0, 10_000, 3))
    monkeypatch.setattr(oop_browser.time, "monotonic", lambda: next(clock))
    fetcher = OopFetcher(on_browser=Mock(), timeout=20)
    fetcher.browser = Mock(port=1)
    return fetcher


def test_oop_navigation_error_is_transient(monkeypatch):
    fetcher = _fake_browser(monkeypatch, navigation={"errorText": "net::ERR_CONNECTION_RESET"})
    try:
        with pytest.raises(OopBrowserTransientError, match="ERR_CONNECTION_RESET"):
            fetcher.get(CHAPTER_URL)
    finally:
        fetcher.close()


@pytest.mark.parametrize("title, transient", [
    ("請稍候…", False),   # the site's check: only the user can pass it
    ("第1章", True),      # the chapter page itself was just slow
])
def test_oop_page_timeout_is_transient_unless_stuck_on_waiting_page(monkeypatch, title, transient):
    page = {"url": CHAPTER_URL, "title": title, "loading": True, "html": None}
    fetcher = _fake_browser(monkeypatch, page=page)
    try:
        with pytest.raises(OopBrowserError, match="未載入章節") as caught:
            fetcher.get(CHAPTER_URL)
    finally:
        fetcher.close()
    assert isinstance(caught.value, FetchError) is transient
