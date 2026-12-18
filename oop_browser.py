"""Load oop.tw pages through a regular browser when they need JavaScript."""
import json
import re
import time
import urllib.request
from urllib.parse import urlsplit

from websockets.exceptions import WebSocketException
from websockets.sync.client import connect

from chrome_cookies import ChromeCookieError, ChromeCookieSession
from fetcher import FetchError, Fetcher

_WAIT_TITLE = re.compile(r"<title>\s*請稍候(?:…|\.{3})\s*</title>", re.I)
_OP_HOSTS = {"www.oop.tw", "oop.tw"}


class OopBrowserError(FetchError):
    """The browser could not open a readable page for this book.

    A FetchError so transient navigation failures, page timeouts and
    WebSocket disconnects go through the normal per-chapter retry and
    failed-chapter handling instead of aborting the whole book.
    """


def _oop_address(url):
    parts = urlsplit(url)
    return parts.scheme == "https" and parts.hostname in _OP_HOSTS


class OopFetcher(Fetcher):
    """Keep one isolated browser per download, only if the HTTP response needs it."""

    def __init__(self, *, on_browser, **kwargs):
        super().__init__(**kwargs)
        self.browser = None
        self.on_browser = on_browser

    def close(self):
        try:
            if self.browser is not None:
                self.browser.close()
        finally:
            self.session.close()

    def get(self, url, referer=None, retries=5):
        if not _oop_address(url):
            raise OopBrowserError("oop.tw 章節連結不在網站的 HTTPS 網域")
        opening = False
        if self.browser is None:
            try:
                html = super().get(url, referer=referer, retries=retries)
            except FetchError:
                if self.last_response_headers.get("cf-mitigated") != "challenge":
                    raise
            else:
                if not (_WAIT_TITLE.search(html) and "/cdn-cgi/challenge-platform/" in html):
                    return html
            self.on_browser()
            self.browser = ChromeCookieSession()
            try:
                self.browser.open(url)
                opening = True
            except (ChromeCookieError, OSError) as exc:
                raise OopBrowserError(f"oop.tw 無法啟動 Chrome／Edge：{exc}") from exc
        return self._read_page(url, navigate=not opening)

    def _read_page(self, url, *, navigate):
        requested = urlsplit(url)
        selector = (
            "#ul_all_chapters a[href]"
            if requested.path.startswith("/abooka/") else "article#article"
        )
        expression = f"""(() => {{
            const node = document.querySelector({json.dumps(selector)});
            return {{url: location.href, title: document.title,
                loading: document.readyState === "loading", html: node?.textContent.trim()
                ? document.documentElement.outerHTML : null}};
        }})()"""
        last_title = ""
        try:
            with urllib.request.urlopen(
                    f"http://127.0.0.1:{self.browser.port}/json/list", timeout=2) as response:
                targets = json.load(response)
            target = next((item for item in targets if item.get("type") == "page"), None)
            if not target:
                raise OopBrowserError("oop.tw 的瀏覽器視窗已關閉")

            with connect(target["webSocketDebuggerUrl"], max_size=None, open_timeout=3,
                         close_timeout=1) as socket:
                deadline = time.monotonic() + self.timeout
                command_id = 0

                def command(method, params):
                    nonlocal command_id
                    command_id += 1
                    socket.send(json.dumps({"id": command_id, "method": method, "params": params}))
                    while True:
                        reply = json.loads(socket.recv(timeout=max(0, deadline - time.monotonic())))
                        if reply.get("id") == command_id:
                            if "error" in reply:
                                raise OopBrowserError("Chrome／Edge 無法讀取 oop.tw 頁面")
                            return reply["result"]

                if navigate:
                    navigation = command("Page.navigate", {"url": url})
                    if navigation.get("errorText"):
                        raise OopBrowserError(f"Chrome／Edge 無法開啟 oop.tw：{navigation['errorText']}")
                while time.monotonic() < deadline:
                    result = command("Runtime.evaluate", {
                        "expression": expression, "returnByValue": True,
                    })
                    page = result["result"].get("value")
                    if page and _oop_address(page["url"]):
                        last_title = page["title"]
                        actual = urlsplit(page["url"])
                        # While the HTML is still arriving, the chapter may be cut short.
                        same_page = (actual.path, actual.query) == (requested.path, requested.query)
                        if same_page and page["html"] and not page["loading"]:
                            return page["html"]
                    time.sleep(0.25)
        except TimeoutError:
            pass
        except (OSError, WebSocketException) as exc:
            raise OopBrowserError(f"無法讀取 oop.tw 的瀏覽器頁面：{exc}") from exc
        raise OopBrowserError(
            f"oop.tw 在瀏覽器中也未載入章節（{last_title or '未收到頁面'}）。"
            "請先用 Chrome／Edge 開啟原網址；"
            "若網站要求驗證，完成後可用下載器的「Cookie…」套用並重試。"
        )
