"""F1：主選單、頁內「我的資料」分類列、手機全螢幕主選單（資料僅為測試資料）。

2026-11-28 使用者覺得動線太複雜：電腦版拿掉小箭頭下拉面板；分類列一排全部攤開，不再按「▾」展開。
"""
import re
from pathlib import Path

import pytest

from app.extensions import db
from app.models import SystemSetting
from tests.mobile_browser import browser, open_page  # noqa: F401（browser 是 fixture）
from tests.test_cloud_storage_routes import login, make_app

ROOT = Path(__file__).resolve().parents[1]


def _header(html):
    return re.search(r'<header class="masthead masthead--app masthead--student">.*?</header>', html, re.S).group(0)


@pytest.fixture()
def page_html(tmp_path):
    client = login(make_app(tmp_path))
    return client.get("/student/learning-profile").get_data(as_text=True)


def test_top_bar_items_are_plain_links_without_dropdown_panels(page_html):
    top = _header(page_html)
    nav = re.search(r'<nav class="mainnav".*?</nav>', top, re.S).group(0)
    assert "mega-toggle" not in nav and "data-mega-toggle" not in top
    assert 'class="mega"' not in top and "data-mega-panel" not in top and "data-mega-scrim" not in top
    for label in ("目標校系", "備審資料", "我的五年", "我的資料", "畢業門檻", "我的待辦"):
        assert re.search(rf'<a [^>]*>{label}', nav), label


def test_mobile_menu_lists_all_five_blocks_with_their_pages_at_once(page_html):
    """F123-9：手機選單打開就看到全部，五個區塊各有圖示與標題，子頁直接列出，沒有第二層。"""
    top = _header(page_html)
    assert re.search(r'<button type="button" class="snav-toggle" data-mnav-toggle aria-expanded="false" aria-controls="student-mobile-menu">', top)
    menu = re.search(r'<div class="mmenu" id="student-mobile-menu".*?</header>', top, re.S).group(0)
    assert menu.count('<section class="mcard') == 6 and menu.count('class="mcard__icon"') == 6
    assert re.findall(r'class="mcard__title"[^>]*>([^<]+)', menu) == ["目標校系", "備審資料", "我的五年", "我的資料", "畢業門檻", "我的待辦"]
    for label in ("成績單", "學習檔案", "專題作品", "實習", "證照", "競賽", "獎狀", "二技", "插大", "推薦排序", "各校備審進度", "自傳", "五年路線", "上傳成績單"):
        assert f">{label}</a>" in menu, label
    assert "data-mega-toggle" not in menu and "data-mega-back" not in menu and "›" not in menu


def test_section_nav_lists_every_category_in_one_row(page_html):
    assert 'class="subnav"' not in page_html
    nav = re.search(r'<nav class="localnav localnav--flat" aria-label="我的資料的分類".*?</nav>', page_html, re.S).group(0)
    assert "localnav__toggle" not in nav and "localnav__quick" not in nav and "hidden" not in nav
    assert re.findall(r'aria-current="page">([^<]+)</a>', nav) == ["成績單"]  # 目前所在頁有標示，而且只有一個
    for label in ("總覽", "成績單", "證照", "獎狀", "活動與經歷", "實習", "學習檔案", "專題與作品集", "我的檔案"):
        assert f">{label}</a>" in nav, label


def test_switch_off_keeps_the_old_main_menu_target(tmp_path):
    app = make_app(tmp_path)
    with app.app_context():
        db.session.add(SystemSetting(key="show_my_data_overview", value="0"))
        db.session.commit()
    html = login(app).get("/student/learning-profile").get_data(as_text=True)
    top = _header(html)
    assert re.search(r'<a href="/student/learning-profile"[^>]*>我的資料</a>', top)
    assert "/student/my-data" not in top and "獎狀" not in top
    listing = re.search(r'class="localnav__row".*?</ul>', html, re.S).group(0)
    assert ">總覽</a>" not in listing and ">獎狀</a>" not in listing


def test_nav_css_follows_the_font_size_and_transparency_rules():
    css = (ROOT / "app/static/css/student-v2/mega-nav.css").read_text(encoding="utf-8")
    assert "backdrop-filter" in css and "prefers-reduced-transparency" in css and 'data-glass="solid"' in css
    assert "prefers-reduced-motion" in css
    assert ".localnav__row a" in css and "min-height: 44px" in css


# ---- 真的用瀏覽器操作 ----
@pytest.mark.parametrize("width", [320, 375, 720])
def test_phone_menu_shows_everything_in_tile_cards_without_overflow(browser, tmp_path, width):
    client = login(make_app(tmp_path))
    with open_page(browser, client, "/student/learning-profile", width=width, height=700) as page:
        page.wait_for_timeout(300)
        assert page.evaluate("document.querySelector('.masthead__inner').getBoundingClientRect().height") < 80
        page.click(".snav-toggle")
        assert page.is_visible("#student-mobile-menu") and page.get_attribute(".snav-toggle", "aria-expanded") == "true"
        # 全部項目都在（先捲到最底下再看，每個連結都有實際大小）
        report = page.evaluate("""() => { const m = document.querySelector('#student-mobile-menu');
          const links = [...m.querySelectorAll('a')];
          const cards = [...m.querySelectorAll('.mcard')].map(c => c.getBoundingClientRect());
          return {n: links.length, small: links.filter(a => a.getBoundingClientRect().height < 44 || a.getBoundingClientRect().width < 20).length,
                  wide: links.filter(a => a.getBoundingClientRect().right > innerWidth + 1 || a.getBoundingClientRect().left < -1).length,
                  cols: new Set(cards.map(c => Math.round(c.left))).size, cardRight: Math.max(...cards.map(c => c.right)),
                  radius: parseFloat(getComputedStyle(m.querySelector('.mcard')).borderTopLeftRadius),
                  sizes: ['mcard__title', 'mcard__link', 'mcard__quick', 'mcard__h'].map(c => parseFloat(getComputedStyle(m.querySelector('.' + c)).fontSize)),
                  current: m.querySelector('.mcard__link[aria-current]') && m.querySelector('.mcard__link[aria-current]').textContent.trim(),
                  scroll: document.documentElement.scrollWidth - document.documentElement.clientWidth}; }""")
        assert report["n"] >= 20 and report["small"] == 0 and report["wide"] == 0, report
        assert report["scroll"] == 0 and report["cardRight"] <= width + 1 and report["radius"] >= 16, report
        assert report["cols"] == (1 if width < 340 else 2), report  # 兩欄，寬度不夠就一欄
        assert report["sizes"][0] >= 18 and report["sizes"][1] >= 18 and report["sizes"][2] >= 16 and report["sizes"][3] >= 14, report
        assert report["current"] == "成績單", report  # 目前所在頁標出來
        assert page.evaluate("document.activeElement.classList.contains('mcard__title')")
        last = page.evaluate("""() => { const m = document.querySelector('#student-mobile-menu'); m.scrollTop = m.scrollHeight;
          const r = [...m.querySelectorAll('a')].pop().getBoundingClientRect(); return [r.bottom, innerHeight]; }""")
        assert last[0] <= last[1] + 1, last  # 捲到底能看到最後一個項目
        page.keyboard.press("Escape")
        assert not page.is_visible("#student-mobile-menu")


@pytest.mark.parametrize("width", [320, 375])
def test_section_row_shows_every_category_on_phone_without_sliding(browser, tmp_path, width):
    """2026-11-28 使用者：左右滑的分類列手機很難用。改成三欄格子，九格一次全部看得到。"""
    client = login(make_app(tmp_path))
    with open_page(browser, client, "/student/portfolio?category=project", width=width) as page:
        page.wait_for_timeout(400)
        info = page.evaluate("""() => { const row = document.querySelector('.localnav__row'); const box = row.getBoundingClientRect();
          const links = [...row.querySelectorAll('a')].map(a => a.getBoundingClientRect());
          return {slide: row.scrollWidth - row.clientWidth, n: links.length,
                  cut: links.filter(r => r.left < box.left - 1 || r.right > box.right + 1).length,
                  minH: Math.min(...links.map(r => r.height)), cols: new Set(links.map(r => Math.round(r.left))).size,
                  page: document.documentElement.scrollWidth - document.documentElement.clientWidth}; }""")
        assert info["n"] >= 9 and info["slide"] <= 0 and info["cut"] == 0 and info["cols"] == 3, info
        assert info["minH"] >= 44 and info["page"] == 0, info


def test_phone_menu_button_shows_its_label(browser, tmp_path):
    client = login(make_app(tmp_path))
    with open_page(browser, client, "/student/files", width=375) as page:
        page.wait_for_timeout(300)
        box = page.evaluate("(() => { const r = document.querySelector('.snav-toggle__text').getBoundingClientRect(); return [r.width, r.height]; })()")
        assert box[0] > 20 and box[1] > 10 and page.inner_text(".snav-toggle").strip() == "選單", box


def test_section_row_on_desktop_shows_all_categories_without_a_toggle(browser, tmp_path):
    client = login(make_app(tmp_path))
    with open_page(browser, client, "/student/learning-profile", width=1280) as page:
        page.wait_for_timeout(300)
        info = page.evaluate("""() => { const row = document.querySelector('.localnav__row');
          const links = [...row.querySelectorAll('a')];
          return {n: links.length, hidden: links.filter(a => !a.offsetParent).length,
                  rows: new Set(links.map(a => Math.round(a.getBoundingClientRect().top))).size,
                  size: parseFloat(getComputedStyle(links[0]).fontSize), toggle: !!document.querySelector('.localnav__toggle')}; }""")
        assert info["n"] >= 9 and info["hidden"] == 0 and info["rows"] == 1 and not info["toggle"], info
        assert info["size"] >= 16, info
