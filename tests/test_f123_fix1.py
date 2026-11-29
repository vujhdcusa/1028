"""F123 第 1 輪修正（審查必修與重要項目）。資料僅為測試資料。"""
import re

import pytest

from app.extensions import db
from app.models import SystemSetting
from tests.mobile_browser import browser, open_page  # noqa: F401（browser 是 fixture）
from tests.test_cloud_storage_routes import login, make_app



def _header(html):
    return re.search(r'<header class="masthead masthead--app masthead--student">.*?</header>', html, re.S).group(0)


# ---- 1、3、5：電腦版下拉面板在 2026-11-28 動線簡化時拿掉，相關測試一起移除 ----


# ---- 4：手機全螢幕選單是對話框 ----
def test_f123_4_mobile_menu_is_a_modal_dialog_with_managed_focus(browser, tmp_path):
    client = login(make_app(tmp_path))
    html = client.get("/student/files").get_data(as_text=True)
    assert re.search(r'<div class="mmenu" id="student-mobile-menu" role="dialog" aria-modal="true" aria-label="主選單"', html)
    with open_page(browser, client, "/student/files", width=375, height=700) as page:
        page.wait_for_timeout(300)
        page.click(".snav-toggle")
        assert page.evaluate("document.activeElement.closest('#student-mobile-menu') !== null && document.activeElement.tagName === 'A'")
        assert page.evaluate("document.querySelector('main').hasAttribute('inert')")
        page.keyboard.press("Escape")
        assert not page.evaluate("document.querySelector('main').hasAttribute('inert')")
        assert page.evaluate("document.activeElement.classList.contains('snav-toggle')")


# ---- 6：手機選單裡的「備審資料」卡片（11-29 目標校系與備審資料拆成兩張卡） ----
def test_f123_6_goal_card_explains_locked_autobiography_and_has_no_duplicate_link(tmp_path):
    app = make_app(tmp_path)
    top = _header(login(app).get("/student/dashboard").get_data(as_text=True))
    goal = top.split('id="mcard-2"', 1)[1].split('<section class="mcard', 1)[0]
    assert re.search(r'>自傳</a>\s*<small class="mega__note">[^<]+</small>', goal)  # 自傳還沒開放時旁邊寫原因
    hrefs = re.findall(r'class="mcard__link" href="([^"]+)"', goal)
    assert len(hrefs) == len(set(hrefs)), hrefs
    assert ">缺件比對</a>" not in goal  # 還沒選目標校系時沒有單一校系的缺件比對連結


# ---- 8：分類列標出目前所在頁 ----
def test_f123_8_current_category_is_marked(tmp_path):
    html = login(make_app(tmp_path)).get("/student/files").get_data(as_text=True)
    nav = re.search(r'<nav class="localnav.*?</nav>', html, re.S).group(0)
    assert re.findall(r'aria-current="page">([^<]+)</a>', nav) == ["我的檔案"]


# ---- 2、7：總覽開關關閉時首頁資料夾保留；開啟時不載入佐證 ----
def test_f123_2_switch_off_keeps_the_home_folders_and_tour_text(tmp_path):
    app = make_app(tmp_path)
    with app.app_context():
        db.session.add(SystemSetting(key="show_my_data_overview", value="0"))
        db.session.commit()
    page = login(app).get("/student/dashboard").get_data(as_text=True)
    assert 'id="folders"' in page and "data-folders" in page and page.count("data-year-folder=") == 5
    assert "看我的資料總覽" not in page
    assert 'data-tour="五年所有資料都收在這裡。"' in page
    assert 'href="#folders" data-open-year="3"' in page


def test_f123_2_switch_on_tour_text_points_to_overview(tmp_path):
    page = login(make_app(tmp_path)).get("/student/dashboard").get_data(as_text=True)
    assert 'id="folders-link"' in page and "我的資料總覽" in re.search(r'id="folders-link"[^>]*data-tour="([^"]+)"', page).group(1)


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
