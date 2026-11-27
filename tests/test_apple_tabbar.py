"""手機底部列（蘋果規範 #25、#27）。資料僅為合成資料。"""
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


def test_minimised_button_has_a_readable_name_and_expands(browser, tmp_path):
    client = login(make_app(tmp_path))
    with open_page(browser, client, "/student/files") as page:
        assert set(page.evaluate(STATE)["labels"]) == {None}
        scroll_down(page)
        state = page.evaluate(STATE)
        assert state["min"] and state["shown"] == 1
        assert state["labels"] == ["目前在：我的資料，按一下展開選單"]
        url = page.url
        page.get_by_role("link", name="目前在：我的資料，按一下展開選單").click()
        page.wait_for_timeout(120)
        state = page.evaluate(STATE)
        assert page.url == url and not state["min"]
        assert set(state["labels"]) == {None}, "展開後用看得到的文字當名稱"
