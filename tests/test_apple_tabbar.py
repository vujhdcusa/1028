"""手機底部列（蘋果規範 #25、#27）。2026-11-28 使用者要動線簡單：底部列固定五格，往下滑也不縮小。資料僅為合成資料。"""
from tests.mobile_browser import browser, open_page, scroll_down  # noqa: F401（browser 是 fixture）
from tests.test_cloud_storage_routes import login, make_app

STATE = """() => {
  const bar = document.querySelector('.sv2-tabbar');
  const shown = [...bar.querySelectorAll('a')].filter(a => getComputedStyle(a).display !== 'none');
  return {min: bar.classList.contains('is-min'), shown: shown.length,
          labels: shown.map(a => a.getAttribute('aria-label'))};
}"""


def test_page_without_current_tab_keeps_the_whole_bar(browser, tmp_path):
    client = login(make_app(tmp_path))
    for path in ("/forms", "/help", "/account/password"):
        with open_page(browser, client, path) as page:
            assert page.locator(".sv2-tabbar [aria-current]").count() == 0, path
            scroll_down(page)
            state = page.evaluate(STATE)
            assert state["shown"] >= 4 and not state["min"], (path, state)


def test_bar_stays_whole_after_scrolling_down(browser, tmp_path):
    client = login(make_app(tmp_path))
    with open_page(browser, client, "/student/files") as page:
        before = page.evaluate(STATE)
        scroll_down(page)
        page.wait_for_timeout(200)
        after = page.evaluate(STATE)
        assert not after["min"] and after["shown"] == before["shown"] >= 4, (before, after)
        assert set(after["labels"]) == {None}, "每一格都用看得到的文字當名稱"
