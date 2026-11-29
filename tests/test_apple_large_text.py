"""字放大到 200% 版面不壞（蘋果規範 #8、#9）。資料僅為合成資料。"""
import pytest

from tests.mobile_browser import browser, open_page  # noqa: F401（browser 是 fixture）
from tests.test_cloud_storage_routes import login, make_app

DOUBLE = "html { font-size: 200% !important; }"

# 整頁可以左右捲多少；超出畫面右緣的字或按鈕（可自己左右捲的區塊除外）
OVERFLOW = """() => {
  const root = document.documentElement, width = root.clientWidth;
  const scroller = e => { for (let p = e.parentElement; p && p !== document.body; p = p.parentElement) {
    if (['auto', 'scroll', 'hidden', 'clip'].includes(getComputedStyle(p).overflowX)) return true; } return false; };
  const out = [...document.querySelectorAll('body a, body button, body input, body h1, body h2, body p, body b, body span')]
    .filter(e => e.checkVisibility({checkVisibilityCSS: true}) && !e.closest('svg, .visually-hidden, .skip-link, .bg-squares'))
    .filter(e => e.getBoundingClientRect().width > 1 && e.getBoundingClientRect().right > width + 1 && !scroller(e))
    .map(e => e.tagName + '.' + e.className + ' ' + e.textContent.trim().slice(0, 12));
  return {extra: root.scrollWidth - width, out: out.slice(0, 5)};
}"""


@pytest.mark.parametrize("width", [320, 375])
@pytest.mark.parametrize("path", ["/student/dashboard", "/student/my-data", "/student/portfolio/new",
                                  "/student/targets", "/help", "/forms"])
def test_student_pages_do_not_scroll_sideways(browser, tmp_path, path, width):
    client = login(make_app(tmp_path))
    with open_page(browser, client, path, width=width, head_css=DOUBLE) as page:
        page.wait_for_timeout(500)
        result = page.evaluate(OVERFLOW)
        assert result == {"extra": 0, "out": []}


@pytest.mark.parametrize("path", ["/", "/privacy"])
def test_public_pages_do_not_scroll_sideways(browser, tmp_path, path):
    with open_page(browser, make_app(tmp_path).test_client(), path, head_css=DOUBLE) as page:
        page.wait_for_timeout(500)
        assert page.evaluate(OVERFLOW)["extra"] == 0


def test_bottom_bar_labels_stay_inside_their_tabs(browser, tmp_path):
    client = login(make_app(tmp_path))
    with open_page(browser, client, "/student/my-data", width=320, head_css=DOUBLE) as page:
        page.wait_for_timeout(700)
        bad = page.evaluate("""() => {
          const width = document.documentElement.clientWidth;
          return [...document.querySelectorAll('.sv2-tab')].filter(tab => {
            const box = tab.getBoundingClientRect(), span = tab.querySelector('span');
            return box.left < 0 || box.right > width + 1 || span.scrollWidth > tab.clientWidth + 1;
          }).map(tab => tab.textContent.trim());
        }""")
        assert bad == []
        height = page.evaluate("document.querySelector('.sv2-tabbar').getBoundingClientRect().height")
        assert height < 812 * 0.25, "底部列不能吃掉四分之一以上的畫面"


@pytest.mark.parametrize("width", [320, 375])
def test_header_stays_on_one_line_at_normal_size(browser, tmp_path, width):
    client = login(make_app(tmp_path))
    with open_page(browser, client, "/student/my-data", width=width) as page:
        page.wait_for_timeout(300)
        assert page.evaluate("document.querySelector('.masthead__inner').getBoundingClientRect().height") < 72


# 展示資料裡才會出現的元件（狀態標籤、目標校系兩個大入口），放一份一樣的標記
PARTS = {
    "/student/files": '<div class="record-card__meta"><span class="status-chip status-chip--confirmed">已確認（導師已看過）</span>'
                      '<span class="tag mono">2025-11-02</span><span class="tag tag--warn">還差一點就達到門檻</span></div>',
    "/student/targets": '<div class="target-find"><a class="target-find__go" href="#"><span><b>用地圖找學校</b>'
                        '<small>點地區、看附近有哪些二技學校</small></span></a></div>',
}


@pytest.mark.parametrize("path", list(PARTS))
def test_labels_and_big_entries_wrap(browser, tmp_path, path):
    client = login(make_app(tmp_path))
    with open_page(browser, client, path, width=320, head_css=DOUBLE) as page:
        page.evaluate("html => document.querySelector('main').insertAdjacentHTML('beforeend', html)", PARTS[path])
        page.wait_for_timeout(300)
        assert page.evaluate(OVERFLOW) == {"extra": 0, "out": []}


def test_header_uses_at_most_two_rows_at_double_size(browser, tmp_path):
    client = login(make_app(tmp_path))
    with open_page(browser, client, "/student/my-data", width=320, head_css=DOUBLE) as page:
        page.wait_for_timeout(500)
        assert page.evaluate("document.querySelector('.masthead__inner').getBoundingClientRect().height") < 160
        toggle = page.locator(".assistant__toggle").bounding_box()
        # 11-30 W07：手機學生頁小助手併進底部列選單，圓鈕不顯示；有顯示時也不能擋住大半畫面
        assert toggle is None or toggle["width"] <= 64, "右下角的小幫手鈕不能擋住大半畫面"
