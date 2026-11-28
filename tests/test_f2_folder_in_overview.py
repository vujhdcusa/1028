"""F2、F3：五年資料從首頁搬到「我的資料總覽」。2026-11-28 動線簡化：總覽預設是分類卡，年級改成一排篩選連結（資料僅為測試資料）。"""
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
    assert re.search(r'<a [^>]*class="folders-link__go"[^>]*href="/student/my-data"[^>]*>看我的資料總覽 →</a>', page)
    # 路線上的節點改連到總覽，並帶年級
    assert 'href="/student/my-data?grade=3"' in page
    assert "data-open-year" not in page


def test_overview_defaults_to_category_cards_with_grade_filter_links(tmp_path):
    page = _html(login(make_app(tmp_path)), "/student/my-data")
    # 預設看分類卡，不是資料夾套資料夾
    assert "data-md-card=" in page and "data-folders" not in page and "folder-tab" not in page
    assert "data-year-folder=" not in page
    nav = page.split('class="md-grade"', 1)[1].split("</nav>", 1)[0]
    assert re.search(r'<a href="/student/my-data" aria-current="page">全部</a>', nav)
    for grade in range(1, 6):
        assert f'href="/student/my-data?grade={grade}"' in nav
    for label in ("專一", "專二", "專三", "專四", "專五"):
        assert label in nav


def test_overview_grade_filter_shows_only_that_year(tmp_path):
    app = make_app(tmp_path)
    with app.app_context():
        student = User.query.filter_by(username="student_syn").one()
        db.session.add(Portfolio(student_id=student.id, title="測試社團活動", category="activity",
                                 created_at=datetime(2026, 1, 1)))
        db.session.commit()
    page = _html(login(app), "/student/my-data?grade=1")
    assert page.count("data-year-folder=") == 1 and 'data-year-folder="1"' in page
    assert "data-md-card=" not in page          # 選了年級就不再同時列分類卡
    assert re.search(r'<a href="/student/my-data\?grade=1" aria-current="page">', page)
    first = page.split('data-year-folder="1"', 1)[1]
    assert first.count("看全部") >= 6 and first.count("＋ 新增") >= 6
    assert 'href="/student/learning-profile/credentials"' in first


def test_overview_unknown_grade_falls_back_to_all(tmp_path):
    page = _html(login(make_app(tmp_path)), "/student/my-data?grade=9")
    assert "data-md-card=" in page and "data-year-folder=" not in page


def test_overview_switch_off_still_redirects_to_transcript(tmp_path):
    app = make_app(tmp_path)
    with app.app_context():
        db.session.add(SystemSetting(key="show_my_data_overview", value="0"))
        db.session.commit()
    client = login(app)
    assert client.get("/student/my-data").status_code == 302
    page = _html(client, "/student/dashboard")
    assert "看我的資料總覽" not in page and 'href="/student/my-data' not in page


# ---- 真的用瀏覽器量三種寬度 ----
import pytest

from tests.mobile_browser import browser, open_page  # noqa: E402,F401（browser 是 fixture）


@pytest.mark.parametrize("width", [375, 768, 1280])
def test_grade_filter_does_not_overflow_and_stays_on_one_line(browser, tmp_path, width):
    client = login(make_app(tmp_path))
    for path in ("/student/my-data", "/student/my-data?grade=3"):
        with open_page(browser, client, path, width=width) as page:
            page.wait_for_timeout(300)
            assert page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth") == 0
            chips = page.evaluate("""() => [...document.querySelectorAll('.md-grade a')].map(a => {
              const r = a.getBoundingClientRect(); return {w: r.width, h: r.height}; })""")
            assert len(chips) == 6
            for chip in chips:
                assert 44 <= chip["h"] <= 60 and chip["w"] > chip["h"], chip   # 一行、不直排、夠大好按
            if width >= 768:
                slide = page.evaluate("(() => { const s = document.querySelector('.md-grade'); return s.scrollWidth - s.clientWidth; })()")
                assert slide <= 0
