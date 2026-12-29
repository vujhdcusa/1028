"""新版版面（2026-11-28）：學生左側欄。開關預設關閉，關閉時學生頁跟現在一樣；打開後學生改用教職員那一套外殼，
分組照使用者自己排的結構（我的檔案、學校獎懲和缺曠、我要升學！、備審資料、畢業門檻）。資料僅為測試資料。"""
import re
from datetime import date

import pytest

from app.extensions import db
from app.models import SystemSetting, User
from app.models.user import StudentProfile
from app.services.journey_service import academic_year_of
from tests.mobile_browser import browser, open_page  # noqa: F401（browser 是 fixture）
from tests.test_cloud_storage_routes import login, make_app


def _app(tmp_path, *, on=True, grade=None):
    app = make_app(tmp_path)
    with app.app_context():
        if on:
            db.session.add(SystemSetting(key="show_new_layout", value="1"))
        if grade:
            student = User.query.filter_by(username="student_syn").one()
            year = academic_year_of(date.today()) - grade + 1
            db.session.add(StudentProfile(user_id=student.id, student_no="TEST0001", admission_year=year))
        db.session.commit()
    return app


def _html(client, path="/student/dashboard"):
    return client.get(path).get_data(as_text=True)


def test_switch_off_keeps_the_old_student_header(tmp_path):
    page = _html(login(_app(tmp_path, on=False)))
    assert 'data-layout="v3"' not in page and 'id="staff-sidebar"' not in page
    assert 'id="student-mainnav"' in page
    assert "layout-v3/student-sidebar" not in page


def test_switch_on_uses_the_left_sidebar_with_the_users_groups(tmp_path):
    page = _html(login(_app(tmp_path)))
    assert re.search(r'<html[^>]*data-staff-ui="student"[^>]*data-layout="v3"', page)
    assert 'id="staff-sidebar"' in page and 'id="student-mainnav"' not in page
    groups = re.findall(r'class="sidebar__group-name">([^<]+)<', page)
    # 11-29 使用者：「我的檔案」子選單恢復（成績單、企業實習、實習履歷、實務專題、檢定證照、課程學習成果）
    assert groups == ["我的檔案", "學校獎懲和缺曠", "我要升學！", "備審資料"], groups
    assert re.search(r'<a class="sidebar__link" href="/student/my-data"', page)  # 11-29：我的資料總覽收在我的檔案底下
    for label in ("我的資料總覽", "成績單", "企業實習", "實務專題", "檢定證照", "課程學習成果", "實習履歷", "匯入獎懲",
                  "幹部、社團、志工服務", "競賽／獎狀", "缺曠記錄", "推薦排序", "升學時程", "備審 A4 與自傳"):
        assert f'<span class="sidebar__text">{label}</span>' in page, label
    # 只有一個子項目的大類直接是一條連結：首頁、畢業門檻
    assert re.search(r'sidebar__link--solo" href="/student/dashboard"[^>]*aria-current="page"', page)
    assert re.search(r'sidebar__link--solo" href="/student/graduation-check"', page)
    # 自傳收在備審資料底下（11-28 使用者第二次決定）
    # 11-29 大類底下那一項原本也叫「備審資料」（重名），改名「各校備審進度」
    assert '<span class="sidebar__text">各校備審進度</span>' in page and '<span class="sidebar__text">備審 A4 與自傳</span>' in page
    assert '<span class="sidebar__text">備審資料</span>' not in page
    # 電腦版「我的檔案」在右下角，不在側欄（11-28 使用者：放側欄太擠）
    assert "sidebar__files" not in page
    # 每一項都連到不同的頁（11-28 逐項檢查：作品集原本和實務專題同一頁）
    hrefs = re.findall(r'<a class="sidebar__link[^"]*" href="([^"]+)"', page.split('id="staff-sidebar"', 1)[1].split("</aside>", 1)[0])
    assert len(hrefs) == len(set(hrefs)), hrefs
    # 全部展開、全部收合合成一顆圖示鈕（11-28 使用者）
    assert page.count("data-groups-toggle") == 1 and 'data-fold-icon="open"' in page and 'data-fold-icon="close"' in page


def test_search_box_is_in_the_top_bar_not_the_sidebar(tmp_path):
    """11-28 使用者：搜尋不要放側欄（頂端列太空），電腦版放頂端列，手機是放大鏡。"""
    page = _html(login(_app(tmp_path)))
    sidebar = page.split('id="staff-sidebar"', 1)[1].split("</aside>", 1)[0]
    assert 'role="search"' not in sidebar
    top = page.split('<header class="topbar"', 1)[1].split("</header>", 1)[0]
    assert re.search(r'<form class="topbar__search" action="/student/search" method="get" role="search">', top)
    assert 'name="q"' in top and "data-student-search-open" in top


def test_brand_goes_to_the_students_own_home_not_the_visitor_page(tmp_path):
    page = _html(login(_app(tmp_path)))
    assert re.search(r'class="sidebar__brand" href="/student/dashboard"', page)
    assert re.search(r'class="topbar__brand" href="/student/dashboard"', page)


def test_page_with_a_category_lights_up_only_its_own_item(tmp_path):
    page = _html(login(_app(tmp_path)), "/student/portfolio?category=coursework")
    lit = re.findall(r'aria-current="page" title="([^"]+)"', page)
    assert lit == ["課程學習成果"], lit  # 11-29：子選單恢復，各類亮自己那一項


@pytest.mark.parametrize("grade", [1, 4, 5])
def test_no_item_is_locked_by_grade(tmp_path, grade):
    """12-01 使用者：「鎖頭拿掉，全部都開給學生用」——任何年級的側欄都沒有鎖頭。（原本專四、專五才開放）"""
    page = _html(login(_app(tmp_path, grade=grade)))
    assert re.findall(r'sidebar__link--locked"[^>]*data-lock-title="([^"]+)"', page) == []
    for label in ("企業實習", "實習履歷", "實務專題"):
        assert f">{label}<" in page
    assert f"學生 · 專{'一二三四五'[grade - 1]}" in page


def test_teacher_pages_are_unchanged_when_the_switch_is_off(tmp_path):
    app = make_app(tmp_path)
    with app.app_context():
        teacher = User(username="teacher_syn", display_name="合成導師", role="teacher")
        teacher.set_password("pw")
        db.session.add(teacher)
        db.session.commit()
    page = _html(login(app, "teacher_syn"), "/teacher/dashboard")
    assert re.search(r'class="sidebar__brand" href="/"', page)  # 開關關閉：跟現在一樣
    assert 'data-layout="v3"' not in page


# ---- 真的開瀏覽器 ----
def test_desktop_sidebar_fits_and_lock_opens_the_reason(browser, tmp_path):
    client = login(_app(tmp_path, grade=2))
    with open_page(browser, client, "/student/dashboard", width=1280, height=800) as page:
        page.wait_for_timeout(300)
        assert page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth") == 0
        assert page.is_visible("#staff-sidebar") and page.is_visible(".topbar__search")
        page.keyboard.press("/")
        assert page.evaluate("document.activeElement.id") == "topbar-search-q"
        page.click("[data-groups-toggle]")  # 先全部收合（預設都展開）
        assert page.evaluate("[...document.querySelectorAll('.sidebar__group-title')].every(t => t.getAttribute('aria-expanded') === 'false')")
        assert page.get_attribute("[data-groups-toggle]", "aria-label") == "全部展開"
        page.click("[data-groups-toggle]")
        assert page.evaluate("[...document.querySelectorAll('.sidebar__group-title')].every(t => t.getAttribute('aria-expanded') === 'true')")
        assert page.locator(".sidebar__link--locked").count() == 0  # 12-01：全部開放，沒有鎖頭


@pytest.mark.parametrize("width", [375, 768])
def test_phone_and_tablet_open_the_same_list_as_a_drawer(browser, tmp_path, width):
    client = login(_app(tmp_path))
    with open_page(browser, client, "/student/dashboard", width=width, height=800) as page:
        page.wait_for_timeout(300)
        assert page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth") == 0
        page.click("[data-sidebar-open]")
        page.wait_for_timeout(300)
        box = page.evaluate("(() => { const r = document.getElementById('staff-sidebar').getBoundingClientRect(); return [r.left, r.right]; })()")
        assert box[0] >= -1 and box[1] <= width + 1, box
        assert page.is_visible("text=學校獎懲和缺曠")


@pytest.mark.parametrize("path,label", [
    ("/student/autobiography/overview", "備審 A4 與自傳"),
    ("/student/autobiography/versions", "備審 A4 與自傳"),
    ("/student/workbench", "各校備審進度"),
    ("/student/targets/24", "各校備審進度"),
    ("/student/targets", "二技"),
    ("/student/targets?track=transfer", "插大"),
    ("/student/targets?view=map&track=transfer", "地圖找學校"),  # 11-29 地圖頁切到插大仍是「地圖找學校」
    ("/student/learning-profile/upload?type=credential", "檢定證照"),
    ("/student/learning-profile/upload?type=transcript", "成績單"),
])
def test_current_item_by_url(tmp_path, path, label):
    """照網址判斷目前在哪一項（不靠舊頁面傳來的名稱）；備審、自傳在沒有目標時會轉到目標校系，所以直接測判斷函式。"""
    from app.services.staff_nav import student_current_href, student_nav_groups
    from types import SimpleNamespace
    app = _app(tmp_path)
    with app.test_request_context():
        groups = student_nav_groups(SimpleNamespace(student_profile=None))
        labels = {href: name for _g, _i, rows in groups for name, href, _ic in rows}
        assert labels.get(student_current_href(groups, path)) == label


@pytest.mark.parametrize("path,label", [
    ("/student/portfolio/new?category=coursework", "課程學習成果"),
    ("/student/my-data", "我的資料總覽"),
    ("/student/portfolio?category=works", "作品集"),
    ("/student/portfolio?category=clubs", "幹部、社團、志工服務"),
    ("/student/learning-profile/upload?type=transcript", "成績單"),
    ("/student/agent/issues", "我的待辦"),
])
def test_each_page_lights_up_its_own_item(tmp_path, path, label):
    page = _html(login(_app(tmp_path)), path)
    lit = re.findall(r'aria-current="page"[^>]*title="([^"]+)"', page.split('id="staff-sidebar"', 1)[1].split("</aside>", 1)[0])
    assert lit == [label], lit


def test_works_and_clubs_pages_have_their_own_titles(tmp_path):
    client = login(_app(tmp_path))
    works = _html(client, "/student/portfolio?category=works")
    assert re.search(r'<h1[^>]*>作品集</h1>', works) and "新增作品" in works
    project = _html(client, "/student/portfolio?category=project")
    assert re.search(r'<h1[^>]*>實務專題</h1>', project)
    clubs = _html(client, "/student/portfolio?category=clubs")
    assert re.search(r'<h1[^>]*>幹部、社團、志工服務</h1>', clubs)


def _crumbs(page):
    band = page.split('class="band__crumbs"', 1)[1].split("</nav>", 1)[0]
    return "／".join(re.findall(r">([^<>／]+)</(?:a|span)>", band))


# 11-29 逐頁檢查：每一項的大標＝側欄名稱、麵包屑＝首頁／大類／名稱（舊頁傳來的「活動與獎懲」「目標校系」「我的五年」不再出現）
@pytest.mark.parametrize("path,title,crumbs", [
    ("/student/targets?track=twotech", "二技", "首頁／我要升學！／二技"),
    ("/student/targets?track=transfer", "插大", "首頁／我要升學！／插大"),
    ("/student/targets?view=map", "地圖找學校", "首頁／我要升學！／地圖找學校"),
    ("/student/award-records", "匯入獎懲", "首頁／學校獎懲和缺曠／匯入獎懲"),
    ("/student/attendance-records", "缺曠記錄", "首頁／學校獎懲和缺曠／缺曠記錄"),
    ("/student/internship-resume", "實習履歷", "首頁／我的檔案／實習履歷"),
    ("/student/matching", "推薦排序", "首頁／我要升學！／推薦排序"),
    ("/student/agent/issues", "我的待辦", "首頁／我要升學！／我的待辦"),
    ("/student/learning-profile", "成績單", "首頁／我的檔案／成績單"),
])
def test_each_item_title_and_breadcrumb_match_the_sidebar(tmp_path, path, title, crumbs):
    page = _html(login(_app(tmp_path, grade=5)), path)
    assert re.search(rf'<h1[^>]*>{title}</h1>', page), title
    assert _crumbs(page) == crumbs, _crumbs(page)


def test_twotech_transfer_and_map_pages_show_only_their_own_content(tmp_path):
    client = login(_app(tmp_path, grade=5))
    twotech = _html(client, "/student/targets?track=twotech")
    assert 'id="my-targets"' in twotech and 'id="target-map-panel"' not in twotech
    assert "match-tabs" not in twotech and "target-find" not in twotech  # 二技、插大在側欄已分開
    transfer = _html(client, "/student/targets?track=transfer")
    assert 'id="my-targets"' in transfer and "插大目標校系可隨時調整" in transfer
    mapped = _html(client, "/student/targets?view=map")
    assert 'id="my-targets"' not in mapped and "target-section-switch" not in mapped  # 測試資料沒有校系，探索區另在 5081 實測
    assert 'href="/student/targets?track=transfer&amp;view=map"' in mapped  # 地圖頁內可切換二技／插大


def test_graduation_page_title_and_breadcrumb(tmp_path):
    page = _html(login(_app(tmp_path, grade=5)), "/student/graduation-check")
    assert re.search(r"<h1>畢業門檻</h1>", page) and 'class="g2-kick g2-crumbs"' in page
    assert "畢業門檻工作台</h1>" not in page


@pytest.mark.parametrize("category", ["internship", "project"])
def test_internship_and_project_pages_have_no_lock_note(tmp_path, category):
    """12-01 使用者：全部開放，頁首不再有上鎖說明。"""
    page = _html(login(_app(tmp_path, grade=3)), f"/student/portfolio?category={category}")
    assert "data-lock-notice" not in page and "專四開放" not in page and "專五開放" not in page


@pytest.mark.parametrize("category", ["internship", "project"])
def test_locked_pages_still_open_for_viewing_and_adding(tmp_path, category):
    """12-01 使用者：「還是讓他看好了，不然都不能用」——還沒到年級照樣看得到、可以先新增；提示用鎖頭。"""
    client = login(_app(tmp_path, grade=3))
    page = _html(client, f"/student/portfolio?category={category}")
    assert f"/student/portfolio/new?category={category}" in page and "🔒" not in page  # 12-01：沒有鎖頭
    assert client.get(f"/student/portfolio/new?category={category}").status_code == 200


def test_page_titles_keep_old_names_when_switch_is_off(tmp_path):
    page = _html(login(_app(tmp_path, on=False)), "/student/portfolio?category=project")
    assert re.search(r'<h1[^>]*>專題與作品集</h1>', page)


def test_phone_bottom_bar_and_my_files_bubbles(tmp_path):
    page = _html(login(_app(tmp_path, grade=2)))
    bar = page.split("data-v3-tabbar", 1)[1].split("</nav>", 1)[0]
    labels = re.findall(r'aria-label="([^"]+)"', bar)
    assert labels == ["首頁（我的五年）", "我要升學", "備審資料", "畢業門檻"], labels
    assert re.search(r'class="v3-tab is-on" href="/student/dashboard"', bar)
    assert '<span class="v3-tab v3-tab--slot"' in bar  # 中間留位置給「我的檔案」
    bubbles = page.split('id="v3-bubbles"', 1)[1].split('data-v3-bubbles-scrim', 1)[0]
    assert re.findall(r'class="v3-bubble__text">([^<]+)<', bubbles)[:8] == [
        "成績單", "檢定證照", "課程學習成果", "企業實習", "實務專題", "競賽／獎狀", "幹部、社團、志工", "作品集"]
    assert "v3-bubble is-locked" not in bubbles  # 12-01：全部開放，手機選單也沒有鎖頭


@pytest.mark.parametrize("width", [375])
def test_phone_bottom_bar_hides_on_scroll_and_bubbles_open(browser, tmp_path, width):
    client = login(_app(tmp_path, grade=2))
    with open_page(browser, client, "/student/portfolio?category=coursework", width=width, height=700) as page:
        page.wait_for_timeout(300)
        assert page.is_visible("[data-v3-tabbar]") and page.is_visible(".v3-files")
        size = page.evaluate("document.querySelector('.v3-files').getBoundingClientRect().width")
        assert 44 <= size <= 64, size  # 資料夾形狀，不要太大
        page.click(".v3-files")
        assert page.is_visible("#v3-bubbles")
        page.keyboard.press("Escape")
        assert not page.is_visible("#v3-bubbles")
        assert not page.is_visible(".topbar__brand")  # 手機頂端列不放標誌
        assert page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth") == 0


def test_phone_bottom_keeps_only_tabbar_and_assistant_lives_in_menu(browser, tmp_path):
    """11-30 W07：手機底部只留底部列——往下滑不藏、小助手圓鈕併進中間「＋」選單、底部固定元件合計不超過 120px。"""
    client = login(_app(tmp_path, grade=2))
    with open_page(browser, client, "/student/portfolio?category=coursework", width=375, height=812) as page:
        page.wait_for_timeout(300)
        assert not page.is_visible(".assistant__toggle")
        page.mouse.wheel(0, 900)
        page.wait_for_timeout(500)
        assert page.is_visible("[data-v3-tabbar]")
        assert not page.evaluate("document.querySelector('[data-v3-tabbar]').classList.contains('is-hidden')")
        covered = page.evaluate("""() => { let top = innerHeight; for (const el of document.querySelectorAll('body *')) {
            const s = getComputedStyle(el); if (s.position !== 'fixed' || s.display === 'none' || s.visibility === 'hidden') continue;
            const r = el.getBoundingClientRect(); if (r.height < 8 || r.width < 8 || r.top < innerHeight * 0.4 || r.top >= innerHeight) continue;
            top = Math.min(top, r.top); } return innerHeight - top; }""")
        assert covered <= 120, covered
        page.click(".v3-files")
        assert page.is_visible("[data-v3-ask]")
        assert page.evaluate("document.querySelector('[data-v3-ask]').getBoundingClientRect().height") >= 44
        page.click("[data-v3-ask]")
        page.wait_for_timeout(300)
        assert not page.is_visible("#v3-bubbles")
        assert page.evaluate("document.querySelector('[data-assistant]').classList.contains('is-open')")


def test_short_page_fits_one_screen_without_extra_8px(browser, tmp_path):
    """11-30 W09：頂端列外距穿過 body 塌陷，短頁總高曾是一屏＋8px（電腦＋12px）。"""
    client = login(_app(tmp_path, grade=2))
    for width, height in ((375, 812), (1280, 800)):
        with open_page(browser, client, "/notifications", width=width, height=height) as page:
            page.wait_for_timeout(300)
            extra = page.evaluate("document.scrollingElement.scrollHeight - innerHeight")
            content = page.evaluate("Math.max(...[...document.querySelectorAll('main *')].map(e => e.getBoundingClientRect().bottom))")
            if content < height - 100:   # 內容本來就不到一屏，就不該能捲
                assert extra <= 0, (width, extra)


def test_desktop_my_files_is_bottom_right_and_hides_on_its_own_pages(browser, tmp_path):
    """比照參考對象：「我的檔案」固定在右下角；在它自己會帶去的頁面不顯示。"""
    client = login(_app(tmp_path, grade=2))
    with open_page(browser, client, "/student/dashboard", width=1280, height=800) as page:
        page.wait_for_timeout(300)
        box = page.evaluate("(() => { const r = document.querySelector('.v3-files').getBoundingClientRect(); return [r.right, r.bottom, innerWidth, innerHeight]; })()")
        assert box[2] - box[0] < 40 and box[3] - box[1] < 40, box  # 右下角
        page.click(".v3-files")
        assert page.is_visible("#v3-bubbles")
    with open_page(browser, client, "/student/my-data", width=1280, height=800) as page:
        page.wait_for_timeout(300)
        assert not page.is_visible(".v3-files")


def test_sidebar_keeps_scroll_position_after_clicking(browser, tmp_path):
    """11-28 使用者：點側欄某一項換頁後，捲動位置要停在原處。"""
    client = login(_app(tmp_path, grade=5))
    with open_page(browser, client, "/student/dashboard", width=1280, height=560) as page:
        page.wait_for_timeout(300)
        page.evaluate("document.querySelector('#staff-sidebar .sidebar__scroll').scrollTop = 260")
        link = page.locator('#staff-sidebar .sidebar__link[href="/student/targets?track=transfer"]')
        link.scroll_into_view_if_needed()  # 11-29 側欄變長，先讓連結在畫面內，點的時候才不會再捲
        before = page.evaluate("document.querySelector('#staff-sidebar .sidebar__scroll').scrollTop")
        assert before > 100
        link.click()
        page.wait_for_load_state("load")
        page.wait_for_timeout(300)
        after = page.evaluate("document.querySelector('#staff-sidebar .sidebar__scroll').scrollTop")
        assert abs(after - before) < 4, (before, after)


@pytest.mark.parametrize("path", ["/student/my-data", "/student/autobiography"])
def test_files_button_hidden_on_its_own_pages_on_desktop(browser, tmp_path, path):
    client = login(_app(tmp_path, grade=5))
    with open_page(browser, client, path, width=1280, height=800) as page:
        page.wait_for_timeout(300)
        assert not page.is_visible(".v3-files")


def test_bubbles_stay_inside_the_screen_on_desktop(browser, tmp_path):
    client = login(_app(tmp_path, grade=5))
    with open_page(browser, client, "/student/dashboard", width=1280, height=720) as page:
        page.wait_for_timeout(300)
        page.click(".v3-files")
        page.wait_for_timeout(900)
        # 11-30 W07：「問小助手」只在手機顯示，電腦版仍是九宮格
        boxes = page.evaluate("[...document.querySelectorAll('#v3-bubbles .v3-bubble')].filter(b => b.getClientRects().length).map(b => b.getBoundingClientRect()).map(r => [r.left, r.top, r.right, r.bottom])")
        assert len(boxes) == 11  # 12-03：多了匯入學校獎懲、缺曠課
        assert all(l >= 0 and t >= 0 and r <= 1280 and b <= 720 for l, t, r, b in boxes), boxes
        # 背景蓋一層霧；省效能模式（data-perf="lite"）本來就會關掉模糊，只留霧色
        fog = page.evaluate("(() => { const s = getComputedStyle(document.querySelector('.v3-bubbles-scrim')); return [s.backdropFilter, s.backgroundColor, document.documentElement.dataset.perf || ''] })()")
        main_filter = page.evaluate("getComputedStyle(document.getElementById('main-content')).filter")
        assert "blur" in main_filter or fog[2] == "lite", (main_filter, fog)
        assert fog[1] != "rgba(0, 0, 0, 0.28)", fog


def test_resume_zoom_mode_on_phone(browser, tmp_path):
    """11-29：手機實習履歷「放大編輯」：全螢幕、紙剛好一頁寬；寫作頁沒有底部列。
    12-01 使用者「切成三步很麻煩」：手機一進來就是放大編輯，上面是「離開」「下載 Word」（專五唯讀沒有儲存草稿）；
    沒有「完成」；畫面變寬就自動退出。"""
    client = login(_app(tmp_path, grade=5))
    with open_page(browser, client, "/student/internship-resume", width=375, height=760) as page:
        page.wait_for_timeout(400)
        assert not page.is_visible(".v3-tabbar")
        # 履歷是紙本表單：科目表不能被手機「一列一張卡」改掉（11-29 使用者：放大時要跟紙本一樣是表格）
        assert page.evaluate("document.querySelectorAll('[data-paper] table.table--stack').length") == 0
        assert page.evaluate("document.documentElement.classList.contains('rz-zoom-on')")
        width = page.evaluate("document.querySelector('[data-paper]').getBoundingClientRect().width")
        assert 300 < width <= 375, width
        assert page.is_visible("[data-rz-zoom-leave]") and page.is_visible(".rz-zoom-bar button[value=download]")
        # 12-01 使用者：要像備審一樣能退出全頁、也能放大 → 手機也有「退出全頁」，右下角「－ 100% ＋」
        assert page.is_visible("[data-rz-zoom-exit]") and page.is_visible("[data-rz-zoom-step='1']")
        before = page.evaluate("parseFloat(document.querySelector('[data-paper]').style.zoom)")
        page.click("[data-rz-zoom-step='1']")
        assert page.evaluate("parseFloat(document.querySelector('[data-paper]').style.zoom)") > before
        assert page.inner_text(".rz-zoom-steps__pct") == "125%"
        page.click("[data-rz-zoom-fit]")
        # 12-01 使用者「手機端不能用編輯」：全螢幕的編輯層不能被當成「底部列」，否則一點輸入框整份履歷被藏、焦點掉
        assert not page.evaluate("document.querySelector('.rz-layout').hasAttribute('data-typing-bottom')")
        page.focus("input[name=period_start]")  # 12-01 實習期間改成日期欄
        page.wait_for_timeout(300)
        assert page.is_visible("input[name=period_start]") and page.evaluate("document.activeElement.name") == "period_start"
        page.set_viewport_size({"width": 1280, "height": 760})
        page.wait_for_timeout(200)
        assert not page.evaluate("document.documentElement.classList.contains('rz-zoom-on')")
        assert page.evaluate("document.querySelector('[data-paper]').style.width") == ""


@pytest.mark.parametrize("path", ["/student/files", "/student/learning-profile"])
def test_student_tables_keep_their_own_phone_layout(browser, tmp_path, path):
    """11-29：教職員「手機表格一列一張卡」不套到學生頁（學生頁有自己的手機排法，套了會把欄名黏在內容前）。"""
    client = login(_app(tmp_path, grade=5))
    with open_page(browser, client, path, width=375, height=760) as page:
        page.wait_for_timeout(300)
        assert page.evaluate("document.querySelectorAll('main table.table--stack').length") == 0


@pytest.mark.usefixtures("resume_closed_from_grade5")  # 12-01 預設改成專五也能存；這裡測專五唯讀的設定
def test_resume_text_undo_shortcut_and_resize(browser, tmp_path):
    """11-29：履歷文字格子裡 Ctrl+Z／Ctrl+Y 用頁面自己的上一步紀錄；格子右下角可以拖拉高度。"""
    client = login(_app(tmp_path, grade=5))
    with open_page(browser, client, "/student/internship-resume", width=1280, height=800) as page:
        page.wait_for_timeout(300)
        area = page.locator("[data-bio-area]").first
        assert area.evaluate("a => getComputedStyle(a).resize") == "vertical"
        area.click()
        page.keyboard.press("Control+End")
        page.keyboard.type("X")
        # 12-01：專五唯讀第一次打字會跳「這裡打的字不會存」視窗，按「知道了」後回到原本的格子繼續打
        page.click("[data-resume-notsaved-ok]")
        # 瀏覽器可能晚約 0.3 秒才送出關窗事件，頁面那時才把游標放回文字最後；等游標真的回來再打，否則會掉字
        page.wait_for_function("() => { const a = document.activeElement; return a.matches('[data-bio-area]') && a.value && a.selectionStart === a.value.length; }")
        page.keyboard.press("Control+End")
        page.keyboard.type("YZ")
        page.wait_for_timeout(1100)
        assert area.input_value().endswith("XYZ")
        page.keyboard.press("Control+z")
        assert not area.input_value().endswith("XYZ")
        page.keyboard.press("Control+y")
        assert area.input_value().endswith("XYZ")


def test_notification_panel_fragment(tmp_path):
    """11-29：鈴鐺小視窗的內容網址只回傳片段（標題、查看全部、清單或空白說明），不是整頁。"""
    client = login(_app(tmp_path, grade=3))
    res = client.get("/notifications/panel")
    assert res.status_code == 200
    body = res.get_data(as_text=True)
    assert 'class="notif-pop__head"' in body and "查看全部" in body
    assert "<html" not in body.lower()


def test_bell_opens_popover_with_arrow(browser, tmp_path):
    """11-29：按鈴鐺不換頁，從鈴鐺下方彈出小視窗，箭頭對準鈴鐺；Esc 關閉。"""
    client = login(_app(tmp_path, grade=3))
    with open_page(browser, client, "/student/my-data", width=1280, height=800) as page:
        page.wait_for_timeout(300)
        page.click("[data-notif-bell]")
        page.wait_for_selector(".notif-pop:not([hidden]) .notif-pop__head")
        assert page.url.endswith("/student/my-data")
        assert page.evaluate("""(() => { const a = document.querySelector('.notif-pop__arrow').getBoundingClientRect(), b = document.querySelector('[data-notif-bell]').getBoundingClientRect();
            return Math.abs((a.left + a.width / 2) - (b.left + b.width / 2)) < 3; })()""")
        page.keyboard.press("Escape")
        assert page.evaluate("document.querySelector('.notif-pop').hidden")


def test_search_finds_every_sidebar_page_and_marks_keyword(tmp_path):
    """11-29：搜尋的「功能」找得到側欄每一頁（含別名），結果頁把打到的字標亮且不會把資料變成網頁程式。"""
    client = login(_app(tmp_path, grade=3))
    data = client.get("/student/search?format=json&q=缺曠").get_json()
    assert any(r[0] == "功能" and r[1] == "缺曠記錄" for r in data["results"])
    assert any(r[1] == "缺曠記錄" for r in client.get("/student/search?format=json&q=請假").get_json()["results"])
    page = client.get("/student/search?q=時程").get_data(as_text=True)
    assert "升學<mark>時程</mark>" in page and "&lt;mark&gt;" not in page
    assert 'class="ssearch__kind is-on"' in page


def test_topbar_search_shows_results_while_typing(browser, tmp_path):
    client = login(_app(tmp_path, grade=3))
    with open_page(browser, client, "/student/dashboard", width=1280, height=800) as page:
        page.wait_for_timeout(300)
        width = page.evaluate("document.querySelector('#topbar-search-q').getBoundingClientRect().width")
        assert width > 250, width  # 不再被排成格子擠成一小格
        page.click("#topbar-search-q")
        page.keyboard.type("時程")
        page.wait_for_selector(".tsearch:not([hidden]) .tsearch__item")
        assert "升學時程" in page.inner_text(".tsearch")
        page.keyboard.press("Escape")
        assert page.evaluate("document.querySelector('.tsearch').hidden")


def _tiny_png():
    import struct, zlib
    raw = b"\x00" + b"\x80\x80\x80" * 4
    def chunk(t, d): return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 4, 1, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def test_manual_credential_is_saved_in_one_page_and_listed_by_grade(tmp_path):
    """11-29：手動登錄同一頁上傳加填寫就存好；證照頁依年級分組、可切清單、每張都有點開的視窗。"""
    import io as _io
    client = login(_app(tmp_path, grade=5))
    with client.session_transaction() as sess:
        token = sess.get("csrf_token")
    page = client.get("/student/learning-profile/upload?type=credential").get_data(as_text=True)
    assert "data-manual-fields" in page and "upload-steps" not in page
    data = {"document_type": "credential", "credential_upload_mode": "manual", "credential_category": "語言檢定",
            "credential_name": "測試檢定（僅為測試資料）", "credential_issuing_organization": "測試單位",
            "credential_level": "B2", "credential_issue_date": "",
            "file": (_io.BytesIO(_tiny_png()), "cert.png")}
    if token:
        data["csrf_token"] = token
    res = client.post("/student/learning-profile/documents", data=data, content_type="multipart/form-data")
    assert res.status_code == 302, res.get_data(as_text=True)[:300]
    cards = client.get("/student/learning-profile/credentials").get_data(as_text=True)
    assert "測試檢定（僅為測試資料）" in cards and 'class="cred-year"' in cards and "cred-dialog" in cards
    assert "未填取得日期" in cards  # 沒填日期的放在最後一組
    assert 'class="cred-row"' in client.get("/student/learning-profile/credentials?view=list").get_data(as_text=True)
    # 必填沒填：留在上傳頁說明，不先存檔
    data2 = dict(data, credential_name="", file=(_io.BytesIO(_tiny_png()), "cert.png"))
    bad = client.post("/student/learning-profile/documents", data=data2, content_type="multipart/form-data")
    assert bad.status_code == 400 and "請填寫證照名稱" in bad.get_data(as_text=True)


def test_transcript_grouped_by_grade_with_card_and_list(tmp_path):
    """11-29：成績單照證照的做法——有分組標題、卡片／清單切換、點開的學期視窗。沒有成績時顯示說明。"""
    client = login(_app(tmp_path, grade=5))
    page = client.get("/student/learning-profile").get_data(as_text=True)
    assert "成績與學分" in page
    assert "確認成績單後，課程會列在這裡" in page or ('class="cred-year"' in page and "tr-dialog" in page)
    assert client.get("/student/learning-profile?view=list").status_code == 200


def test_a4_fullscreen_on_three_sizes(browser, tmp_path):
    """11-29：自傳 A4 編輯區「全景」：電腦、平板、手機都鋪滿畫面、整頁不捲、Esc 退出。"""
    from app.models import AdmissionProgram, StudentTarget

    app = _app(tmp_path, grade=5)
    with app.app_context():
        student = User.query.filter_by(username="student_syn").one()
        program = AdmissionProgram(program_code="SYN-A4", admission_year=116,
                                   school_name="合成測試學校", department_name="測試科系",
                                   admission_category="管理類")
        db.session.add(program)
        db.session.flush()
        program_id = program.id
        db.session.add(StudentTarget(student_id=student.id, rule_version_id=program_id))
        db.session.commit()
    client = login(app)
    result = client.post("/student/autobiography/manual", data={
        "program_id": program_id, "proud": "僅為測試資料",
    })
    assert result.status_code == 302
    for width, height in ((1280, 800), (768, 1000), (375, 760)):
        with open_page(browser, client, "/student/autobiography", width=width, height=height) as page:
            page.wait_for_timeout(400)
            assert page.locator("[data-a4-full]").count() == 1
            # 12-29：工具列曾每一格畫面都重排，「⋯ 更多」一打開就被關掉；修好後也不能超出畫面
            assert page.evaluate("""() => new Promise((done) => {
                let moves = 0;
                const watch = new MutationObserver(() => { moves += 1; });
                watch.observe(document.querySelector(".f5-top"), { childList: true });
                setTimeout(() => { watch.disconnect(); done(moves); }, 500);
            })""") == 0, width
            assert page.evaluate("(() => { const b = document.querySelector('.f5-top'); return b.scrollWidth - b.clientWidth; })()") <= 1, width
            if not page.locator("[data-a4-full]").is_visible():  # 工具列太擠時收在「⋯ 更多」裡
                page.locator("[data-f5-more] > summary").click()
            page.locator("[data-a4-full]").click()
            page.wait_for_timeout(300)
            box = page.evaluate("(() => { const r = document.querySelector('.bio-paper-workspace').getBoundingClientRect(); return [r.top, r.left, r.width, r.height, innerWidth, innerHeight]; })()")
            assert abs(box[0]) < 1 and abs(box[2] - box[4]) < 2 and abs(box[3] - box[5]) < 2, (width, box)
            assert page.evaluate("getComputedStyle(document.documentElement).overflowY") == "hidden"
            page.keyboard.press("Escape")
            assert not page.evaluate("document.documentElement.classList.contains('a4-full')")


def test_awards_page_like_credentials(tmp_path):
    """11-29：獎狀照證照的做法——有卡片／清單切換；沒有獎狀時顯示說明。"""
    client = login(_app(tmp_path, grade=5))
    page = client.get("/student/awards").get_data(as_text=True)
    assert "新增一張獎狀" in page
    assert "還沒有獎狀" in page or ('class="cred-year"' in page and "cred-dialog" in page)
    assert client.get("/student/awards?view=list").status_code == 200


def test_phone_drawer_head_ok_even_if_collapsed_on_desktop(browser, tmp_path):
    """11-29：電腦上收合過側欄（瀏覽器記住 collapsed），手機選單的「全部收合」仍要在、叉叉在最右上角。"""
    client = login(_app(tmp_path, grade=5))
    with open_page(browser, client, "/student/dashboard", width=513, height=777) as page:
        page.evaluate("localStorage.setItem('staff-sidebar', 'collapsed')")
        page.reload()
        page.wait_for_timeout(300)
        page.click("[data-sidebar-open]")
        page.wait_for_timeout(400)
        assert page.is_visible("#staff-sidebar [data-groups-toggle]")
        gap = page.evaluate("(() => { const h = document.querySelector('#staff-sidebar .sidebar__head').getBoundingClientRect(), c = document.querySelector('#staff-sidebar .sidebar__close').getBoundingClientRect(); return h.right - c.right; })()")
        assert gap < 20, gap


def test_works_page_like_credentials(tmp_path):
    """11-29：作品集照證照的做法——新增鈕、年級分組或空白說明、清單也能開；實務專題維持原本的抽屜排法。"""
    client = login(_app(tmp_path, grade=5))
    page = client.get("/student/portfolio?category=works").get_data(as_text=True)
    assert "works-page" in page and "＋ 新增作品" in page and "<section class=\"pf-cabinet\"" not in page
    assert "還沒有作品" in page or 'class="cred-year"' in page
    assert client.get("/student/portfolio?category=works&view=list").status_code == 200
    assert "<section class=\"pf-cabinet\"" in client.get("/student/portfolio?category=project").get_data(as_text=True)


def test_page_change_shows_a_thin_top_progress_line_every_time(browser, tmp_path):
    """11-29 使用者：換頁大卡片只在等超過 0.3 秒時跳出來，看起來隨機、礙眼 → 改成頂端 3px 細進度線，每次換頁都一樣。"""
    client = login(_app(tmp_path))
    page_html = _html(client)
    assert 'class="v3-progress" data-v3-progress' in page_html and "v3-loader" not in page_html
    with open_page(browser, client, "/student/dashboard", width=1280, height=800) as page:
        page.wait_for_timeout(300)
        line = page.locator("[data-v3-progress]")
        box = line.bounding_box()
        assert box["y"] == 0 and box["height"] == 3 and box["width"] >= 1279  # 貼在最上面、整條寬、3px
        assert page.evaluate("getComputedStyle(document.querySelector('[data-v3-progress] > span')).opacity") == "0"  # 平常看不到
        page.click('#staff-sidebar a[href="/student/graduation-check"]')
        page.wait_for_load_state("load")
        cls = page.get_attribute("[data-v3-progress]", "class")
        assert "is-arrive" in cls, cls  # 新頁接著上一頁的線跑滿
        page.wait_for_timeout(900)
        assert page.evaluate("getComputedStyle(document.querySelector('[data-v3-progress] > span')).opacity") == "0"  # 跑滿後淡出



def test_files_group_holds_clubs_and_works(tmp_path):
    """11-29 使用者同意（問題 5）：作品集、幹部社團志工移到「我的檔案」，學校獎懲和缺曠只剩學校匯入的與競賽獎狀。"""
    page = _html(login(_app(tmp_path)))
    sidebar = page.split('id="staff-sidebar"', 1)[1].split("</aside>", 1)[0]
    school = sidebar.split('data-sidebar-group="學校獎懲和缺曠"', 1)[1].split("</section>", 1)[0]
    files = sidebar.split('data-sidebar-group="我的檔案"', 1)[1].split("</section>", 1)[0]
    assert re.findall(r'class="sidebar__text">([^<]+)<', school) == ["匯入獎懲", "競賽／獎狀", "缺曠記錄"]
    assert "幹部、社團、志工服務" in files and "作品集" in files


def test_workbench_lists_each_school_or_explains(tmp_path):
    """11-29（問題 2）：「各校備審進度」不再直接跳走；沒有目標校系時留在這頁說明。舊版頂端選單也拆出「備審資料」，同樣到這頁。"""
    page = _html(login(_app(tmp_path)), "/student/workbench")
    assert "還沒有目標校系" in page and "去二技選學校" in page
    assert "<title>各校備審進度｜" in page
    old = login(_app(tmp_path / "old", on=False)).get("/student/workbench")
    assert old.status_code == 200 and "還沒有目標校系" in old.get_data(as_text=True)


def test_awards_page_lists_competitions(tmp_path):
    """11-29（問題 4）：沒有獎狀照片的競賽紀錄也列在「競賽／獎狀」。"""
    from app.models import Portfolio
    app = _app(tmp_path)
    with app.app_context():
        student = User.query.filter_by(username="student_syn").one()
        db.session.add(Portfolio(student_id=student.id, category="competition", title="測試程式競賽（僅為測試資料）",
                                 status="draft", source="student"))
        db.session.commit()
    page = _html(login(app), "/student/awards")
    contests = page.split('id="contests-title"', 1)[1]
    assert "測試程式競賽（僅為測試資料）" in contests and "還沒有獎狀照片" in contests


def test_tab_title_and_heading_follow_renamed_items(tmp_path):
    """11-29：分頁標題＝側欄名稱（原本「實習」「學習檔案」等舊名）；自傳頁大標跟著改名為「備審 A4 與自傳」。"""
    client = login(_app(tmp_path))
    assert "<title>企業實習｜" in _html(client, "/student/portfolio?category=internship")
    assert "<title>課程學習成果｜" in _html(client, "/student/portfolio?category=coursework")
    bio = _html(client, "/student/autobiography")
    if "/student/autobiography" in bio and 'class="band' in bio:
        assert "<title>備審 A4 與自傳｜" in bio
    clubs = _html(client, "/student/portfolio?category=clubs")
    assert "<h2>幹部、社團、志工服務</h2>" in clubs
