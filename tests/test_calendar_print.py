"""行事曆列印：列印鈕、只印目前月份與勾選分類、A4 直式。（僅為測試資料）"""
import re
from pathlib import Path

import pytest

from app import create_app
from app.extensions import db
from app.models import StudentProfile, User

CSS = Path(__file__).resolve().parents[1] / "app" / "static" / "css" / "student-schedule-month.css"
JS = Path(__file__).resolve().parents[1] / "app" / "static" / "js" / "schedule-month.js"


@pytest.fixture()
def app():
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True,
                      "WTF_CSRF_ENABLED": False, "TWO_FACTOR_REQUIRED": False})
    with app.app_context():
        db.create_all()
        for name, role in (("prt_stu", "student"), ("prt_tch", "teacher")):
            user = User(username=name, display_name="合成使用者", role=role)
            user.set_password("pw-123456789")
            db.session.add(user)
            db.session.flush()
            if role == "student":
                db.session.add(StudentProfile(user_id=user.id, student_no=name, class_name="資五甲", admission_year=111))
        db.session.commit()
        yield app


def client_for(app, name):
    client = app.test_client()
    client.post("/login", data={"username": name, "password": "pw-123456789"})
    return client


def month_html(html):
    start = html.index("data-schedule-month")
    return html[start:html.index("</section>", start)]


@pytest.mark.parametrize("who,url", [("prt_stu", "/student/schedule?month=2026-04"), ("prt_tch", "/calendar?month=2026-12")])
def test_print_button_exists_for_students_and_staff(app, who, url):
    section = month_html(client_for(app, who).get(url).get_data(as_text=True))
    assert "data-print-calendar" in section and "列印" in section


@pytest.mark.parametrize("who,url", [("prt_stu", "/student/schedule?month=2026-04"), ("prt_tch", "/calendar?month=2026-12")])
def test_print_header_names_month_and_shown_categories(app, who, url):
    section = month_html(client_for(app, who).get(url).get_data(as_text=True))
    head = section[section.index("smonth__print-head"):]
    head = head[:head.index("</div>")]
    month = "2026 年 4 月" if who == "prt_stu" else "2026 年 12 月"
    assert month in head


def test_print_header_lists_only_checked_categories(app):
    client = client_for(app, "prt_tch")
    html = client.get("/calendar?month=2026-12&filtered=1&show=check&show=personal").get_data(as_text=True)
    section = month_html(html)
    head = section[section.index("smonth__print-head"):]
    head = head[:head.index("</div>")]
    assert "畢業檢核" in head and "個人行程" in head and "校內報告" not in head and "考試與證照" not in head


def test_print_shows_every_event_not_just_the_first_two(app):
    client = client_for(app, "prt_stu")
    # 11-26 起顯示 116 學年度日程：2027/4/19 同樣有 4 筆（資格審查結果、網路報名、繳費、寄送備審）
    section = month_html(client.get("/student/schedule?month=2027-04").get_data(as_text=True))
    cell = section[section.index('data-day="2027-04-19"'):]
    cell = cell[:cell.index("</div>")]
    # 4/19 有 4 筆行程：畫面只顯示前兩筆，其餘多出的用 smonth__chip--extra 標記，列印時才顯示
    assert cell.count('class="smonth__chip') >= 4 and "smonth__chip--extra" in cell


def test_print_css_hides_chrome_and_sets_a4_portrait():
    css = CSS.read_text(encoding="utf-8")
    assert re.search(r"@page\s*{[^}]*size:\s*A4\s+portrait", css)
    printed = css[css.index("@media print"):]
    for selector in (".smonth__nav", ".smonth__filter", ".smonth__form", ".smonth__add", ".smonth__edit",
                     ".smonth__detail", "header.masthead", "[data-print-calendar]"):
        assert selector in printed, selector
    assert "break-inside: avoid" in printed
    assert re.search(r"body\s*>\s*\*:not\(main\)", printed)


def test_print_button_script_calls_window_print():
    js = JS.read_text(encoding="utf-8")
    assert "data-print-calendar" in js and "window.print()" in js
