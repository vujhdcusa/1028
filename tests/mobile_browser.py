"""手機版面測試用：把 Flask 測試客戶端的回應交給無頭瀏覽器畫出來，不用另外開伺服器。資料僅為合成資料。

電腦上沒有可用的瀏覽器（或沒裝 playwright）時，用到它的測試會略過。
"""
from contextlib import contextmanager
from urllib.parse import urlsplit

import pytest

ORIGIN = "http://app.test"


@pytest.fixture(scope="module")
def browser():
    sync_api = pytest.importorskip("playwright.sync_api")
    with sync_api.sync_playwright() as playwright:
        for options in ({"channel": "msedge"}, {"channel": "chrome"}, {}):
            try:
                instance = playwright.chromium.launch(**options)
                break
            except Exception:  # 這台電腦沒有這一種瀏覽器就試下一種
                continue
        else:
            pytest.skip("沒有可用的瀏覽器")
        yield instance
        instance.close()


@contextmanager
def open_page(browser, client, path, width=375, height=812, storage=None, head_css="", **context):
    """用 client（已登入的 Flask 測試客戶端）開 path。
    storage 是開頁前先寫進 localStorage 的值；head_css 是一開頁就生效的樣式（例如放大的字級）。
    """
    context.setdefault("reduced_motion", "reduce")
    ctx = browser.new_context(viewport={"width": width, "height": height}, locale="zh-TW", **context)
    for key, value in (storage or {}).items():
        ctx.add_init_script(f"localStorage.setItem({key!r}, {value!r})")

    def serve(route):
        url = route.request.url
        if not url.startswith(ORIGIN) or route.request.method != "GET":
            return route.abort()
        parts = urlsplit(url)
        response = client.get(parts.path + (f"?{parts.query}" if parts.query else ""), follow_redirects=True)
        body, kind = response.get_data(), response.headers.get("Content-Type", "text/html")
        if head_css and kind.startswith("text/html"):
            body = body.replace(b"</head>", f"<style>{head_css}</style></head>".encode(), 1)
        route.fulfill(status=response.status_code, body=body, headers={"Content-Type": kind})
        response.close()

    ctx.route("**/*", serve)
    page = ctx.new_page()
    try:
        page.goto(ORIGIN + path, wait_until="load")
        page.wait_for_timeout(150)
        yield page
    finally:
        ctx.close()


def scroll_down(page, to=500):
    """把頁面撐高後往下捲，讓「捲動時縮小」的程式跑起來。"""
    page.evaluate("document.querySelector('main').style.minHeight = '3000px';"
                  "document.documentElement.style.scrollBehavior = 'auto'")
    page.evaluate("window.scrollTo(0, 60)")
    page.wait_for_timeout(60)
    page.evaluate(f"window.scrollTo(0, {to})")
    page.wait_for_timeout(120)
