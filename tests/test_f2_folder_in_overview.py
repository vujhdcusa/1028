"""F2、F3：五年資料夾從首頁搬到「我的資料總覽」，依年級分頁；手機版面不溢出（資料僅為測試資料）。"""
import re
from datetime import datetime
from pathlib import Path

from app.extensions import db
from app.models import Portfolio, SystemSetting, User
from tests.test_cloud_storage_routes import login, make_app

ROOT = Path(__file__).resolve().parents[1]


def _html(client, path):
    return client.get(path).get_data(as_text=True)


def test_home_has_no_folders_only_a_link_to_overview(tmp_path):
    page = _html(login(make_app(tmp_path)), "/student/dashboard")
    assert 'id="folders"' not in page and "data-folders" not in page and "data-year-folder" not in page
    assert re.search(r'<a [^>]*class="folders-link__go"[^>]*href="/student/my-data"[^>]*>看我的資料夾 →</a>', page)
    # 路線上的節點改連到總覽，並帶年級
    assert 'href="/student/my-data?grade=3"' in page
    assert "data-open-year" not in page


def test_overview_is_a_folder_with_five_year_tabs(tmp_path):
    app = make_app(tmp_path)
    with app.app_context():
        student = User.query.filter_by(username="student_syn").one()
        db.session.add(Portfolio(student_id=student.id, title="測試社團活動", category="activity",
                                 created_at=datetime(2026, 1, 1)))
        db.session.commit()
    page = _html(login(app), "/student/my-data")
    assert "data-folders" in page
    tabs = re.findall(r'<button class="folder-tab"[^>]*role="tab"|<button class="folder-tab" type="button" role="tab"', page)
    assert len(tabs) == 5
    for label in ("專一", "專二", "專三", "專四", "專五"):
        assert label in page
    assert page.count("data-year-folder=") == 5
    # 每個分類都有「看全部」和「新增」
    first = page.split('data-year-folder="1"', 1)[1].split('data-year-folder="2"', 1)[0]
    assert first.count("看全部") >= 6 and first.count("＋ 新增") >= 6
    assert 'href="/student/learning-profile/credentials"' in first


def test_overview_year_query_picks_the_tab(tmp_path):
    page = _html(login(make_app(tmp_path)), "/student/my-data?grade=4")
    tab = re.search(r'<button class="folder-tab"[^>]*id="tab-4"[^>]*data-initial="(\w+)"', page, re.S)
    assert tab and tab.group(1) == "true"


def test_overview_switch_off_still_redirects_to_transcript(tmp_path):
    app = make_app(tmp_path)
    with app.app_context():
        db.session.add(SystemSetting(key="show_my_data_overview", value="0"))
        db.session.commit()
    client = login(app)
    assert client.get("/student/my-data").status_code == 302
    page = _html(client, "/student/dashboard")
    assert "看我的資料夾" not in page and 'href="/student/my-data' not in page


# ---- F3：手機版面 ----
def _css():
    return (ROOT / "app/static/css/student-my-data.css").read_text(encoding="utf-8")


def test_f3_tabs_scroll_sideways_with_fade_and_never_wrap():
    css = _css()
    assert ".md-folder .folder-tabs" in css and "overflow-x: auto" in css
    assert "white-space: nowrap" in css           # 「專三 目前」不折行、不直排
    assert "writing-mode: horizontal-tb" in css
    assert "mask-image" in css or "linear-gradient" in css  # 右邊緣漸淡提示
    assert "flex: 0 0 auto" in css                # 分頁不被擠扁
    assert "overflow-x: clip" in css or "min-width: 0" in css


def test_f3_overview_loads_folder_script_and_fade_hint(tmp_path):
    page = _html(login(make_app(tmp_path)), "/student/my-data")
    assert "data-folder-scroll" in page and "js/components.js" in page


# ---- F3：真的用瀏覽器量三種寬度 ----
import pytest

from tests.mobile_browser import browser, open_page  # noqa: E402,F401（browser 是 fixture）


@pytest.mark.parametrize("width", [375, 768, 1280])
def test_f3_folder_does_not_overflow_and_tab_text_stays_on_one_line(browser, tmp_path, width):
    client = login(make_app(tmp_path))
    with open_page(browser, client, "/student/my-data?grade=3", width=width) as page:
        page.wait_for_timeout(300)
        assert page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth") == 0
        shape = page.evaluate("""() => [...document.querySelectorAll('.md-folder .folder-tab')].map(t => {
          const r = t.getBoundingClientRect(); const c = t.querySelector('.folder-tab__count').getBoundingClientRect();
          const n = t.querySelector('.folder-tab__name').getBoundingClientRect();
          return {w: r.width, h: r.height, countW: c.width, countH: c.height, nameH: n.height,
                  now: !!t.querySelector('.folder-tab__now')}; })""")
        assert len(shape) == 5
        for tab in shape:
            assert tab["h"] <= 64 and tab["w"] > tab["h"], tab           # 不直排、不擠成兩行
            assert tab["countH"] < 32 and tab["countW"] > tab["countH"], tab  # 筆數完整、一行
            assert tab["nameH"] < 32, tab
        assert shape[2]["now"] is False or shape[2]["h"] <= 64
        # 手機窄版：分頁列能左右滑（內容比外框寬時 scrollWidth 大於 clientWidth），電腦版不用滑
        slide = page.evaluate("(() => { const s = document.querySelector('.md-folder .folder-tabs'); return s.scrollWidth - s.clientWidth; })()")
        if width >= 768:
            assert slide <= 0
        assert page.evaluate("getComputedStyle(document.querySelector('.md-folder .folder-tabs')).overflowX") == "auto"
