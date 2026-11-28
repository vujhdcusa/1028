"""字放大後版面要好看：導覽列不變形、東西不被切掉（使用者 11-28 回報）。資料僅為合成資料。"""
import pytest

from tests.mobile_browser import browser, open_page  # noqa: F401（browser 是 fixture）
from tests.test_cloud_storage_routes import login, make_app

DOUBLE = "html { font-size: 200% !important; }"
HEIGHT = "document.querySelector('.masthead__inner').getBoundingClientRect().height"
# 分頁列、分段按鈕裡超出自己容器右緣（被切掉）的項目
CUT = """selector => [...document.querySelectorAll(selector)].filter(box => box.checkVisibility())
  .flatMap(box => { const edge = box.getBoundingClientRect().right;
    return [...box.querySelectorAll('a, button')].filter(a => a.getBoundingClientRect().right > edge + 1).map(a => a.textContent.trim()); })"""


@pytest.mark.parametrize("width", [320, 375])
@pytest.mark.parametrize("path", ["/", "/login"])
def test_public_header_stays_one_row(browser, tmp_path, path, width):
    with open_page(browser, make_app(tmp_path).test_client(), path, width=width, head_css=DOUBLE) as page:
        page.wait_for_timeout(400)
        assert page.evaluate(HEIGHT) < 80
        assert page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth") == 0


@pytest.mark.parametrize("width", [320, 375])
def test_student_header_stays_one_row_on_phone(browser, tmp_path, width):
    client = login(make_app(tmp_path))
    with open_page(browser, client, "/student/my-data", width=width, head_css=DOUBLE) as page:
        page.wait_for_timeout(400)
        assert page.evaluate(HEIGHT) < 80


def test_desktop_header_and_tabs_at_largest_slider(browser, tmp_path):
    client = login(make_app(tmp_path))
    with open_page(browser, client, "/student/files", width=1280, height=720, storage={"ui-fs": "24"}) as page:
        page.wait_for_timeout(400)
        assert page.evaluate(HEIGHT) < 80, "電腦版頂端列不能折成兩行"
        assert page.evaluate(CUT, ".localnav__inner") == [], "分類列的連結不能被切掉"  # 2026-11-28：分類一排攤開，可以換行
        assert page.evaluate("document.querySelector('.localnav__row [aria-current=page]').textContent.trim()") == "我的檔案"


@pytest.mark.parametrize("storage", [{}, {"ui-fs": "24"}])
@pytest.mark.parametrize("width", [320, 375, 600, 721, 768, 900, 1280])
def test_student_header_is_the_same_full_round_bar_as_staff(browser, tmp_path, width, storage):
    """使用者 11-28：學生頂端列的圓角要和系統管理員的一樣（整條全圓角），而且維持一行。"""
    client = login(make_app(tmp_path))
    with open_page(browser, client, "/student/files", width=width, storage=storage) as page:
        page.wait_for_timeout(300)
        height = page.evaluate(HEIGHT)
        radius = page.evaluate("parseFloat(getComputedStyle(document.querySelector('.masthead__inner')).borderTopLeftRadius)")
        assert height < 80 and radius >= height / 2, (height, radius)
        assert page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth") == 0


def test_segments_long_buttons_and_notice_are_not_cut(browser, tmp_path):
    client = login(make_app(tmp_path))
    with open_page(browser, client, "/student/targets", width=320, head_css=DOUBLE) as page:
        page.evaluate("""() => document.querySelector('main').insertAdjacentHTML('beforeend',
          '<nav class="match-tabs seg" id="seg"><a class="button button--small" href="#">二技（107）</a><a class="button button--small button--line" href="#">插大（54）</a></nav>'
          + '<p class="notice notice--warn" id="note">目前清單依官方簡章整理：116 學年度；115 學年度。新學年度簡章公告後會更新。</p>'
          + '<a class="button" id="long" href="#">實習履歷（給企業，專四起）填寫</a>')""")
        page.wait_for_timeout(300)
        assert page.evaluate(CUT, "#seg") == []
        assert page.evaluate("(() => { const n = document.querySelector('#note'); return n.scrollHeight - n.clientHeight; })()") <= 1
        shape = page.evaluate("(() => { const b = document.querySelector('#long'); return [parseFloat(getComputedStyle(b).borderTopLeftRadius), b.getBoundingClientRect().height]; })()")
        assert shape[0] <= 24 < shape[1] / 2 + 24, "折行的按鈕是圓角方塊，不是大橢圓"


def test_home_title_does_not_break_into_three_lines(browser, tmp_path):
    client = login(make_app(tmp_path))
    with open_page(browser, client, "/student/dashboard", width=375, head_css=DOUBLE) as page:
        lines = page.evaluate("""() => { const h = document.querySelector('.route-map__title');
          return Math.round(h.getBoundingClientRect().height / parseFloat(getComputedStyle(h).lineHeight || 1)); }""")
        assert lines <= 2


def test_headings_balance_their_lines(browser, tmp_path):
    client = login(make_app(tmp_path))
    with open_page(browser, client, "/student/files") as page:
        assert page.evaluate("getComputedStyle(document.querySelector('main h1')).textWrapStyle") == "balance"


def test_phone_subnav_tabs_stay_compact(browser, tmp_path):
    client = login(make_app(tmp_path))
    with open_page(browser, client, "/student/files", width=375, head_css=DOUBLE) as page:
        page.wait_for_timeout(300)
        # 2026-11-28：手機分類列是三欄格子，九格都看得到、不左右滑
        assert page.evaluate("(() => { const r = document.querySelector('.localnav__row'); return r.scrollWidth - r.clientWidth; })()") <= 0
        assert page.evaluate(CUT, ".localnav__inner") == []


def test_year_notice_is_not_clipped_at_large_text(browser, tmp_path):
    client = login(make_app(tmp_path))
    with open_page(browser, client, "/student/targets", width=320, head_css=DOUBLE) as page:
        page.evaluate("""() => document.querySelector('main').insertAdjacentHTML('beforeend',
          '<p class="notice notice--warn" data-year-notice id="year">目前清單依官方簡章整理：116 學年度；115 學年度。新學年度簡章公告後會更新。</p>')""")
        page.wait_for_timeout(200)
        assert page.evaluate("(() => { const n = document.querySelector('#year'); return n.scrollHeight - n.clientHeight; })()") <= 1


@pytest.mark.parametrize("width", [320, 375])
def test_public_home_title_stays_on_screen(browser, tmp_path, width):
    with open_page(browser, make_app(tmp_path).test_client(), "/", width=width, head_css=DOUBLE) as page:
        page.wait_for_timeout(500)
        edges = page.evaluate("[...document.querySelectorAll('.film__title span')].map(s => { const r = s.getBoundingClientRect(); return [r.left, r.right]; })")
        assert edges and all(left >= -1 and right <= width + 1 for left, right in edges), edges


def test_demo_login_number_is_not_split(browser, tmp_path):
    accounts = [{"role": "student", "label": "學生", "username": "113534901", "password": "demo1234", "name": "合成", "note": "測試帳號"}]
    app = make_app(tmp_path, DEMO_ACCOUNTS=accounts)
    with open_page(browser, app.test_client(), "/login", width=1280, height=720, storage={"ui-fs": "24"}) as page:
        lines = page.evaluate("""() => { const c = document.querySelector('.demo-login__cred');
          const range = document.createRange(); range.selectNodeContents(c);
          return new Set([...range.getClientRects()].map(r => Math.round(r.top))).size; }""")
        assert lines <= 2, "學號與密碼各一行"
