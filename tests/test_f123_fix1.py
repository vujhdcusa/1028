"""F123 第 1 輪修正（審查必修與重要項目）。資料僅為測試資料。"""
import re

import pytest

from app.extensions import db
from app.models import SystemSetting
from tests.mobile_browser import browser, open_page  # noqa: F401（browser 是 fixture）
from tests.test_cloud_storage_routes import login, make_app

ITEM = ".mainnav__item:has([aria-controls='mega-data'])"
TOGGLE = ".mainnav [aria-controls='mega-data']"


def _header(html):
    return re.search(r'<header class="masthead masthead--app masthead--student">.*?</header>', html, re.S).group(0)


# ---- 1：遮罩不能蓋住面板與頂端列（一定要用真的滑鼠） ----
def test_f123_1_mouse_click_on_panel_link_navigates(browser, tmp_path):
    client = login(make_app(tmp_path))
    with open_page(browser, client, "/student/files", width=1280, height=800) as page:
        page.wait_for_timeout(300)
        page.hover(f"{ITEM} > a")
        page.wait_for_selector("#mega-data", state="visible")
        page.hover("#mega-data .mega__link >> text=成績單")
        page.mouse.down()
        page.mouse.up()
        page.wait_for_url("**/student/learning-profile")
        assert page.url.endswith("/student/learning-profile")


def test_f123_1_panel_stays_open_while_mouse_rests_on_the_menu_item(browser, tmp_path):
    client = login(make_app(tmp_path))
    with open_page(browser, client, "/student/files", width=1280, height=800) as page:
        page.wait_for_timeout(300)
        page.hover(f"{ITEM} > a")
        page.wait_for_selector("#mega-data", state="visible")
        seen = []
        for _ in range(10):
            page.wait_for_timeout(100)
            seen.append(page.is_visible("#mega-data"))
        assert all(seen), seen


def test_f123_1_scrim_is_below_the_panel_and_header():
    from pathlib import Path
    css = Path("app/static/css/student-v2/mega-nav.css").read_text(encoding="utf-8")
    scrim = int(re.search(r"\.mega-scrim \{[^}]*z-index: (\d+)", css).group(1))
    panel = int(re.search(r"\.mega \{[^}]*z-index: (\d+)", css).group(1))
    inner = int(re.search(r"\.masthead--student \.masthead__inner \{[^}]*z-index: (\d+)", css).group(1))
    assert scrim < panel <= inner


# ---- 5：先滑過再點箭頭，面板不能被關掉 ----
def test_f123_5_click_after_hover_pins_the_panel(browser, tmp_path):
    client = login(make_app(tmp_path))
    with open_page(browser, client, "/student/files", width=1280, height=800) as page:
        page.wait_for_timeout(300)
        page.hover(f"{ITEM} > a")
        page.wait_for_selector("#mega-data", state="visible")
        page.hover(TOGGLE)
        page.mouse.down()
        page.mouse.up()
        page.wait_for_timeout(500)
        assert page.is_visible("#mega-data")
        page.mouse.move(640, 760)  # 釘住後移開滑鼠也不收
        page.wait_for_timeout(500)
        assert page.is_visible("#mega-data")
        page.keyboard.press("Escape")
        assert not page.is_visible("#mega-data")


# ---- 3：鍵盤 Tab 順序 ----
def test_f123_3_tab_leaves_the_panel_to_the_next_menu_item_and_shift_tab_returns(browser, tmp_path):
    client = login(make_app(tmp_path))
    with open_page(browser, client, "/student/files", width=1280, height=800) as page:
        page.wait_for_timeout(300)
        page.focus(TOGGLE)
        page.keyboard.press("Enter")
        first = page.evaluate("document.activeElement.className")
        assert "mega__title" in first
        page.keyboard.press("Shift+Tab")
        assert page.evaluate("document.activeElement.getAttribute('aria-controls')") == "mega-data"
        assert page.is_visible("#mega-data")
        page.evaluate("[...document.querySelectorAll('#mega-data a')].pop().focus()")
        page.keyboard.press("Tab")
        assert page.evaluate("document.activeElement.textContent.trim()") == "畢業門檻"
        assert not page.is_visible("#mega-data")


# ---- 4：手機全螢幕選單是對話框 ----
def test_f123_4_mobile_menu_is_a_modal_dialog_with_managed_focus(browser, tmp_path):
    client = login(make_app(tmp_path))
    html = client.get("/student/files").get_data(as_text=True)
    assert re.search(r'<div class="mmenu" id="student-mobile-menu" role="dialog" aria-modal="true" aria-label="主選單"', html)
    with open_page(browser, client, "/student/files", width=375, height=700) as page:
        page.wait_for_timeout(300)
        page.click(".snav-toggle")
        assert page.evaluate("document.activeElement.classList.contains('mmenu__row')")
        assert page.evaluate("document.querySelector('main').hasAttribute('inert')")
        page.keyboard.press("Tab")
        page.focus("#student-mobile-menu [aria-controls='mega-data']")
        page.keyboard.press("Enter")  # 用鍵盤進第二層
        assert page.evaluate("document.activeElement.hasAttribute('data-mega-back')")
        page.click("#mega-data [data-mega-back]")
        page.keyboard.press("Escape")
        assert not page.evaluate("document.querySelector('main').hasAttribute('inert')")


def test_f123_4_touch_into_second_level_moves_focus_to_back(browser, tmp_path):
    client = login(make_app(tmp_path))
    with open_page(browser, client, "/student/files", width=375, height=700) as page:
        page.wait_for_timeout(300)
        page.click(".snav-toggle")
        page.click("#student-mobile-menu [aria-controls='mega-data']")
        assert page.evaluate("document.activeElement.hasAttribute('data-mega-back')")


# ---- 6：目標與備審面板 ----
def test_f123_6_goal_panel_explains_locked_autobiography_and_has_no_duplicate_link(tmp_path):
    app = make_app(tmp_path)
    top = _header(login(app).get("/student/dashboard").get_data(as_text=True))
    goal = top.split('id="mega-goal"', 1)[1].split('<div class="mega" id=', 1)[0]
    assert re.search(r'>自傳</a>\s*<small class="mega__note">[^<]+</small>', goal)  # 自傳還沒開放時旁邊寫原因
    hrefs = re.findall(r'class="mega__link" href="([^"]+)"', goal)
    assert len(hrefs) == len(set(hrefs)), hrefs
    assert ">備審資料</a>" not in goal  # 還沒選目標校系時只留「目標校系」


# ---- 8：區域導覽列右邊的目前頁連結 ----
def test_f123_8_quick_link_of_the_current_page_is_marked(tmp_path):
    html = login(make_app(tmp_path)).get("/student/files").get_data(as_text=True)
    nav = re.search(r'<nav class="localnav".*?</nav>', html, re.S).group(0)
    assert re.search(r'class="localnav__quick"[^>]*aria-current="page"[^>]*>我的檔案</a>', nav)


# ---- 2、7：總覽開關關閉時首頁資料夾保留；開啟時不載入佐證 ----
def test_f123_2_switch_off_keeps_the_home_folders_and_tour_text(tmp_path):
    app = make_app(tmp_path)
    with app.app_context():
        db.session.add(SystemSetting(key="show_my_data_overview", value="0"))
        db.session.commit()
    page = login(app).get("/student/dashboard").get_data(as_text=True)
    assert 'id="folders"' in page and "data-folders" in page and page.count("data-year-folder=") == 5
    assert "看我的資料夾" not in page
    assert 'data-tour="五年所有資料都收在這裡。"' in page
    assert 'href="#folders" data-open-year="3"' in page


def test_f123_2_switch_on_tour_text_points_to_overview(tmp_path):
    page = login(make_app(tmp_path)).get("/student/dashboard").get_data(as_text=True)
    assert 'id="folders-link"' in page and "我的資料夾" in re.search(r'id="folders-link"[^>]*data-tour="([^"]+)"', page).group(1)


def test_f123_7_home_loads_evidence_only_when_it_still_shows_the_folders(tmp_path, monkeypatch):
    import app.routes.main as main
    calls = []
    real = main.build_journey

    def spy(user, *args, **kwargs):
        calls.append(kwargs.get("include_evidence", False))
        return real(user, *args, **kwargs)

    monkeypatch.setattr(main, "build_journey", spy)
    app = make_app(tmp_path)
    client = login(app)
    client.get("/student/dashboard")
    assert calls and calls[-1] is False
    with app.app_context():
        db.session.add(SystemSetting(key="show_my_data_overview", value="0"))
        db.session.commit()
    client.get("/student/dashboard")
    assert calls[-1] is True
    assert "add_links" not in open("app/templates/student_home.html", encoding="utf-8").read()
