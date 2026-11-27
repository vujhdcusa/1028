"""F1：主選單的圓角大型下拉選單、頁內「區域導覽列」、手機全螢幕主選單（資料僅為測試資料）。"""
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


def test_three_items_with_children_get_panels_and_two_stay_plain_links(page_html):
    top = _header(page_html)
    nav = re.search(r'<nav class="mainnav".*?</nav>', top, re.S).group(0)
    toggles = re.findall(r'<button type="button" class="mega-toggle"[^>]*>', nav)
    controls = [re.search(r'aria-controls="([^"]+)"', t).group(1) for t in toggles]
    assert len(toggles) == 3 and all('aria-expanded="false"' in t and "data-mega-toggle" in t for t in toggles)
    for panel_id in controls:  # 每顆按鈕指到頁首裡真的存在、預設收起來的面板
        assert re.search(rf'<div class="mega" id="{panel_id}"[^>]*hidden', top)
    # 沒有子頁的兩項維持一般連結
    for label in ("畢業門檻", "我的待辦"):
        assert re.search(rf'<a [^>]*>{label}', nav) and f"展開{label}" not in nav


def test_data_panel_groups_categories_and_has_quick_links(page_html):
    top = _header(page_html)
    panel = top.split('<div class="mega" id="mega-data"', 1)[1].split('<div class="mega" id=', 1)[0]
    for group in ("修課紀錄", "課程學習成果", "多元表現"):
        assert re.search(rf'<h3 class="mega__h"[^>]*>{group}</h3>', panel), group
    for label in ("成績單", "學習檔案", "專題作品", "實習", "證照", "競賽", "獎狀"):
        assert f">{label}</a>" in panel, label
    side = panel.split('class="mega__side"', 1)[1]
    for label in ("我的檔案", "上傳成績單", "新增經歷", "總覽"):
        assert re.search(rf'class="mega__quick"[^>]*>{label}</a>', side), label
    assert "data-mega-back" in panel and "‹ 返回" in panel  # 手機進入下一層後的返回


def test_mobile_menu_is_a_separate_fullscreen_layer_controlled_by_the_menu_button(page_html):
    top = _header(page_html)
    assert re.search(r'<button type="button" class="snav-toggle" data-mnav-toggle aria-expanded="false" aria-controls="student-mobile-menu">', top)
    menu = re.search(r'<div class="mmenu" id="student-mobile-menu"[^>]*hidden>.*?</ul>', top, re.S).group(0)
    assert re.search(r'<button type="button" class="mmenu__row" data-mega-toggle aria-expanded="false" aria-controls="mega-data">我的資料 ›</button>', menu)
    assert ">畢業門檻</a>" in menu


def test_section_nav_replaces_the_ten_tab_bar(page_html):
    assert 'class="subnav"' not in page_html
    nav = re.search(r'<nav class="localnav" aria-label="我的資料".*?</nav>', page_html, re.S).group(0)
    assert re.search(r'class="localnav__title"[^>]*>我的資料</a>', nav)
    assert re.search(r'<button type="button" class="localnav__toggle" data-localnav-toggle aria-expanded="false" aria-controls="localnav-list">成績單', nav)
    listing = nav.split('id="localnav-list"', 1)[1]
    assert re.findall(r'aria-current="page">([^<]+)</a>', listing) == ["成績單"]  # 目前所在頁有標示，而且只有一個
    for label in ("總覽", "成績單", "證照", "獎狀", "活動與經歷", "實習", "學習檔案", "專題與作品集", "我的檔案"):
        assert f">{label}</a>" in listing, label
    for label in ("我的檔案", "上傳成績單", "新增經歷"):
        assert re.search(rf'class="localnav__quick"[^>]*>{label}</a>', nav), label


def test_switch_off_keeps_the_old_main_menu_target(tmp_path):
    app = make_app(tmp_path)
    with app.app_context():
        db.session.add(SystemSetting(key="show_my_data_overview", value="0"))
        db.session.commit()
    html = login(app).get("/student/learning-profile").get_data(as_text=True)
    top = _header(html)
    assert re.search(r'<a href="/student/learning-profile"[^>]*>我的資料</a>', top)
    assert "/student/my-data" not in top and "獎狀" not in top
    listing = re.search(r'id="localnav-list".*?</ul>', html, re.S).group(0)
    assert ">總覽</a>" not in listing and ">獎狀</a>" not in listing


def test_nav_css_follows_the_font_size_and_transparency_rules():
    css = (ROOT / "app/static/css/student-v2/mega-nav.css").read_text(encoding="utf-8")
    assert "backdrop-filter" in css and "prefers-reduced-transparency" in css and 'data-glass="solid"' in css
    assert "prefers-reduced-motion" in css
    for selector, size in ((".mega__link", 18), (".mega__quick", 16), (".mega__h", 14)):
        rule = re.search(re.escape(selector) + r" \{[^}]*font-size: (\d+)px", css)
        assert rule and int(rule.group(1)) >= size, selector


# ---- 真的用瀏覽器操作 ----
OPEN_DATA = "document.querySelector('.mainnav [aria-controls=\"mega-data\"]').click()"


def test_desktop_panel_opens_closes_with_esc_and_outside_click_and_text_sizes(browser, tmp_path):
    client = login(make_app(tmp_path))
    # 使用者在帳號選單自己調過玻璃效果（有選擇就照他的選擇），這樣才量得到模糊
    with open_page(browser, client, "/student/files", width=1280, height=800, storage={"ui-glass-v": "40"}) as page:
        page.wait_for_timeout(300)
        # 測試機常被「精簡特效」判成實心；先換成一般玻璃，才量得到模糊
        page.evaluate("document.documentElement.removeAttribute('data-perf'); document.documentElement.classList.remove('reduced-motion'); document.dispatchEvent(new Event('perfchange'))")
        page.evaluate(OPEN_DATA)
        page.wait_for_timeout(200)
        assert page.get_attribute(".mainnav [aria-controls='mega-data']", "aria-expanded") == "true"
        assert page.is_visible("#mega-data")
        sizes = page.evaluate("""() => { const f = s => parseFloat(getComputedStyle(document.querySelector(s)).fontSize);
          const h = s => document.querySelector(s).getBoundingClientRect().height;
          return {link: f('#mega-data .mega__link'), quick: f('#mega-data .mega__quick'), head: f('#mega-data .mega__h'),
                  linkH: h('#mega-data .mega__link'), quickH: h('#mega-data .mega__quick'),
                  radius: parseFloat(getComputedStyle(document.querySelector('#mega-data')).borderTopLeftRadius),
                  blur: getComputedStyle(document.querySelector('#mega-data')).backdropFilter}; }""")
        assert sizes["link"] >= 18 and sizes["quick"] >= 16 and sizes["head"] >= 14, sizes
        assert sizes["linkH"] >= 44 and sizes["quickH"] >= 44 and sizes["radius"] >= 16, sizes
        assert "blur" in sizes["blur"], sizes
        assert page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth") == 0
        # 降低透明度（玻璃效果調到實心）時改成實心底
        page.evaluate("document.documentElement.setAttribute('data-glass', 'solid')")
        solid = page.evaluate("(() => { const s = getComputedStyle(document.querySelector('#mega-data')); return [s.backdropFilter, s.backgroundColor]; })()")
        assert solid[0] == "none" and not solid[1].endswith(", 0)") and "/" not in solid[1], solid
        page.keyboard.press("Escape")
        assert not page.is_visible("#mega-data")
        assert page.get_attribute(".mainnav [aria-controls='mega-data']", "aria-expanded") == "false"
        page.evaluate(OPEN_DATA)
        assert page.is_visible("#mega-data")
        page.mouse.click(640, 760)  # 面板外面
        assert not page.is_visible("#mega-data")


def test_system_reduced_transparency_gives_a_solid_panel(browser, tmp_path):
    """這台測試機的 Windows 關了透明效果（prefers-reduced-transparency），沒有手動調過玻璃時面板必須是實心。"""
    client = login(make_app(tmp_path))
    with open_page(browser, client, "/student/files", width=1280, height=800) as page:
        page.wait_for_timeout(300)
        if not page.evaluate("matchMedia('(prefers-reduced-transparency: reduce)').matches"):
            pytest.skip("這台電腦沒有要求減少透明度")
        page.evaluate(OPEN_DATA)
        solid = page.evaluate("(() => { const s = getComputedStyle(document.querySelector('#mega-data')); return [s.backdropFilter, s.backgroundColor]; })()")
        assert solid[0] == "none" and "/" not in solid[1] and not solid[1].endswith(", 0)"), solid


def test_desktop_keyboard_can_open_the_panel_and_reach_its_links(browser, tmp_path):
    client = login(make_app(tmp_path))
    with open_page(browser, client, "/student/files", width=1280, height=800) as page:
        page.wait_for_timeout(300)
        page.focus(".mainnav [aria-controls='mega-data']")
        page.keyboard.press("Enter")
        assert page.is_visible("#mega-data")
        page.keyboard.press("Tab")
        assert page.evaluate("document.activeElement.closest('#mega-data') !== null")
        page.keyboard.press("Escape")
        assert page.evaluate("document.activeElement.getAttribute('aria-controls')") == "mega-data"


@pytest.mark.parametrize("width", [320, 375])
def test_phone_menu_goes_two_levels_with_back_and_does_not_overflow(browser, tmp_path, width):
    client = login(make_app(tmp_path))
    with open_page(browser, client, "/student/files", width=width, height=700) as page:
        page.wait_for_timeout(300)
        assert page.evaluate("document.querySelector('.masthead__inner').getBoundingClientRect().height") < 80
        page.click(".snav-toggle")
        assert page.is_visible("#student-mobile-menu") and page.get_attribute(".snav-toggle", "aria-expanded") == "true"
        page.click("#student-mobile-menu [aria-controls='mega-data']")
        assert page.is_visible("#mega-data") and page.is_visible("#mega-data [data-mega-back]")
        box = page.evaluate("(() => { const r = document.querySelector('#mega-data').getBoundingClientRect(); return [r.width, r.height]; })()")
        assert box[0] >= width - 1 and box[1] >= 600, box  # 全螢幕
        assert page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth") == 0
        page.click("#mega-data [data-mega-back]")
        assert not page.is_visible("#mega-data") and page.is_visible("#student-mobile-menu")
        page.keyboard.press("Escape")
        assert not page.is_visible("#student-mobile-menu")


def test_section_nav_collapses_to_current_page_name_on_phone(browser, tmp_path):
    client = login(make_app(tmp_path))
    with open_page(browser, client, "/student/learning-profile/credentials", width=375) as page:
        page.wait_for_timeout(300)
        assert page.is_visible(".localnav__toggle") and not page.is_visible(".localnav__quick")
        assert page.inner_text(".localnav__toggle").replace("▾", "").strip() == "證照"
        assert not page.is_visible("#localnav-list")
        page.click(".localnav__toggle")
        assert page.is_visible("#localnav-list") and page.get_attribute(".localnav__toggle", "aria-expanded") == "true"
        heights = page.evaluate("[...document.querySelectorAll('#localnav-list a')].map(a => a.getBoundingClientRect().height)")
        assert min(heights) >= 44
        assert page.evaluate("document.querySelector('#localnav-list [aria-current=page]').textContent.trim()") == "證照"
        assert page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth") == 0


def test_section_nav_on_desktop_shows_title_left_and_quick_links_right(browser, tmp_path):
    client = login(make_app(tmp_path))
    with open_page(browser, client, "/student/learning-profile", width=1280) as page:
        page.wait_for_timeout(300)
        title = page.evaluate("document.querySelector('.localnav__title').getBoundingClientRect().left")
        quick = page.evaluate("document.querySelector('.localnav__quick').getBoundingClientRect().left")
        assert title < quick and page.is_visible(".localnav__quick")
        assert page.evaluate("parseFloat(getComputedStyle(document.querySelector('.localnav__quick')).fontSize)") >= 16
