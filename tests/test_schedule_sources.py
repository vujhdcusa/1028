"""招生日程與各校日期都要有出處連結，並標出在 PDF 第幾頁。（僅為測試資料）"""
import csv
from pathlib import Path

import pytest

from app import create_app
from app.extensions import db
from app.models import StudentCalendarEvent, StudentProfile, User
from app.services import student_calendar
from app.services.admission_schedule import SCHEDULE_FILE, latest_timeline

# 對照官方 PDF（115enterdate.pdf，共 2 頁）的結果：第 1 頁到「指定項目甄審」，第 2 頁從「查詢甄審總成績」開始
PAGE_BY_KEYWORD = {
    "簡章網路下載": 1, "報名資格審查：": 1, "資格審查結果查詢": 1, "網路報名": 1, "繳交報名費": 1,
    "向甄審校院繳費": 1, "各校公告指定項目甄審時間": 1, "指定項目甄審": 1,
    "查詢甄審總成績": 2, "各校公告正、備取名單": 2, "登記就讀志願序": 2, "統一分發放榜": 2, "報到截止": 2,
}


def test_every_csv_row_has_a_page_number_matching_the_official_pdf():
    with open(SCHEDULE_FILE, encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert rows and all((row.get("頁碼") or "").isdigit() for row in rows)
    seen = set()
    for row in rows:
        for keyword, page in PAGE_BY_KEYWORD.items():
            if keyword in row["項目"]:
                assert int(row["頁碼"]) == page, row["項目"]
                seen.add(keyword)
    assert seen == set(PAGE_BY_KEYWORD), set(PAGE_BY_KEYWORD) - seen


def test_timeline_events_carry_page():
    events = latest_timeline("skill_review")["events"]
    assert all(isinstance(event["page"], int) for event in events)


@pytest.fixture()
def app():
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True,
                      "WTF_CSRF_ENABLED": False, "TWO_FACTOR_REQUIRED": False})
    with app.app_context():
        db.create_all()
        user = User(username="src1", display_name="合成學生", role="student")
        user.set_password("pw-123456789")
        db.session.add(user)
        db.session.flush()
        db.session.add(StudentProfile(user_id=user.id, student_no="src1", class_name="資五甲", admission_year=111))
        db.session.commit()
        yield app


def login(app):
    client = app.test_client()
    client.post("/login", data={"username": "src1", "password": "pw-123456789"})
    return client


def test_month_detail_links_to_the_pdf_page(app):
    client = login(app)
    detail = client.get("/student/schedule?month=2027-05&day=2027-05-07").get_data(as_text=True)
    block = detail[detail.index("data-month-detail"):]
    assert "第 2 頁" in block and "116enterdate.pdf#page=2" in block
    first = client.get("/student/schedule?month=2027-04&day=2027-04-08").get_data(as_text=True)
    block = first[first.index("data-month-detail"):]
    assert "第 1 頁" in block and "116enterdate.pdf#page=1" in block


def test_bottom_list_shows_link_and_page_for_every_row(app):
    html = login(app).get("/student/schedule").get_data(as_text=True)
    section = html[html.index('aria-labelledby="skill-title"'):]
    section = section[:section.index("</section>")]
    count = len(latest_timeline("skill_review")["events"])
    assert section.count("#page=") == count and section.count("第 1 頁") + section.count("第 2 頁") == count


def add_target(app):
    from app.models import AdmissionProgram, StudentTarget
    user = User.query.filter_by(username="src1").one()
    program = AdmissionProgram(program_code="S-1", admission_year=116, school_name="測試科技大學",
                               department_name="資訊管理系", status="published")
    db.session.add(program)
    db.session.flush()
    target = StudentTarget(student_id=user.id, rule_version_id=program.id)
    db.session.add(target)
    db.session.commit()
    return target.id


def post_date(client, target_id, **override):
    data = {"label": "報名截止", "day": "2026-12-10"}
    data.update(override)
    return client.post(f"/student/schedule/targets/{target_id}/dates", data=data)


def test_school_date_keeps_source_url_and_page(app):
    client = login(app)
    target_id = add_target(app)
    assert post_date(client, target_id, source_url="https://admission.example.edu.tw/guide.pdf",
                     source_page="7").status_code == 302
    row = StudentCalendarEvent.query.one()
    assert row.source_url == "https://admission.example.edu.tw/guide.pdf" and row.source_page == 7
    detail = client.get("/student/schedule?month=2026-12&day=2026-12-10").get_data(as_text=True)
    block = detail[detail.index("data-month-detail"):]
    assert "guide.pdf#page=7" in block and "第 7 頁" in block


@pytest.mark.parametrize("bad", [
    {"source_url": "javascript:alert(1)"}, {"source_url": "ftp://x.edu.tw/a.pdf"}, {"source_url": "x" * 501},
    {"source_page": "0"}, {"source_page": "abc"}, {"source_page": "10000"},
])
def test_school_date_rejects_unsafe_source(app, bad):
    client = login(app)
    target_id = add_target(app)
    assert post_date(client, target_id, **bad).status_code == 302  # 12-02：存不了改成回原頁並保留內容
    assert StudentCalendarEvent.query.count() == 0


def test_school_date_without_source_is_still_fine(app):
    client = login(app)
    assert post_date(client, add_target(app)).status_code == 302
    row = StudentCalendarEvent.query.one()
    assert row.source_url is None and row.source_page is None
    assert student_calendar.CATEGORIES["target"]


def test_migration_adds_source_columns(tmp_path):
    from sqlalchemy import inspect
    app = create_app({"SQLALCHEMY_DATABASE_URI": f"sqlite:///{tmp_path / 'm.db'}", "TESTING": True})
    assert app.test_cli_runner().invoke(args=["db", "upgrade"]).exit_code == 0
    with app.app_context():
        columns = {c["name"] for c in inspect(db.engine).get_columns("student_calendar_events")}
        assert {"target_id", "source_url", "source_page"} <= columns
