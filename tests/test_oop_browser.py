from unittest.mock import Mock

import pytest

import oop_browser
from fetcher import FetchError, Fetcher
from oop_browser import OopBrowserError, OopFetcher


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
