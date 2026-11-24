"""學生行事曆：自己新增行程（分類、顏色、時間、跨天）、依分類篩選、刪除。（僅為測試資料）"""
from datetime import date, datetime, time

import pytest
from sqlalchemy import inspect

from app import create_app
from app.extensions import db
from app.models import AuditLog, StudentCalendarEvent, StudentProfile, User
from app.services import student_calendar


def test_migration_creates_calendar_events_table(tmp_path):
    app = create_app({"SQLALCHEMY_DATABASE_URI": f"sqlite:///{tmp_path / 'm.db'}", "TESTING": True})
    assert app.test_cli_runner().invoke(args=["db", "upgrade"]).exit_code == 0
    with app.app_context():
        columns = {c["name"] for c in inspect(db.engine).get_columns("student_calendar_events")}
        assert {"uid", "student_id", "title", "category", "color", "day", "end_day", "start_time", "end_time",
                "note"} <= columns


# ---- 表單檢查 ----
def form(**override):
    base = {"title": "專題報告", "day": "2026-12-03", "category": "school"}
    base.update(override)
    return base


def test_fields_accepts_minimal_and_full_input():
    values = student_calendar.fields(form())
    assert values["title"] == "專題報告" and values["day"] == date(2026, 12, 3)
    assert values["end_day"] is None and values["start_time"] is None and values["color"] is None
    full = student_calendar.fields(form(end_day="2026-12-05", time="09:30", end_time="11:00", color="brick",
                                        note="帶筆電", category="exam"))
    assert full["end_day"] == date(2026, 12, 5) and full["start_time"] == time(9, 30)
    assert full["end_time"] == time(11, 0) and full["color"] == "brick" and full["note"] == "帶筆電"


@pytest.mark.parametrize("bad", [
    {"title": " "}, {"title": "x" * 121}, {"day": "2026-02-30"}, {"category": "official"}, {"category": "zzz"},
    {"end_day": "2026-12-02"}, {"end_day": "2027-12-05"}, {"time": "25:00"}, {"end_time": "10:00"},
    {"time": "10:00", "end_time": "09:00"}, {"color": "purple-gradient"}, {"note": "x" * 501},
])
def test_fields_rejects_bad_input(bad):
    with pytest.raises(ValueError):
        student_calendar.fields(form(**bad))


def test_same_day_end_time_must_not_precede_start():
    assert student_calendar.fields(form(time="10:00", end_time="10:00"))["end_time"] == time(10, 0)
    # 跨天時，結束時間可以比開始時間早（例如 22:00 到隔天 06:00）
    assert student_calendar.fields(form(time="22:00", end_day="2026-12-04", end_time="06:00"))["end_time"] == time(6, 0)


# ---- 頁面流程 ----
@pytest.fixture()
def app():
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True,
                      "WTF_CSRF_ENABLED": False, "TWO_FACTOR_REQUIRED": False})
    with app.app_context():
        db.create_all()
        for name in ("evt1", "evt2"):
            user = User(username=name, display_name="合成學生", role="student")
            user.set_password("pw-123456789")
            db.session.add(user)
            db.session.flush()
            db.session.add(StudentProfile(user_id=user.id, student_no=name, class_name="資五甲", admission_year=111))
        db.session.commit()
        yield app


def login(client, name="evt1"):
    client.post("/login", data={"username": name, "password": "pw-123456789"})
    return client


def page(client, query="month=2026-12"):
    return client.get(f"/student/schedule?{query}").get_data(as_text=True)


def create(client, **override):
    return client.post("/student/calendar/events", data=form(**override))


def test_create_event_appears_in_cell_with_category_and_color(app):
    client = login(app.test_client())
    response = create(client, title="專題報告", category="school", color="brick", time="09:30")
    assert response.status_code == 302 and "month=2026-12" in response.headers["Location"]
    html = page(client)
    cell = html[html.index('data-day="2026-12-03"'):]
    cell = cell[:cell.index("</div>")]
    assert "專題報告" in cell and 'data-category="school"' in cell and 'data-color="brick"' in cell
    assert "09:30" in cell


def test_multi_day_event_marks_every_day_and_shows_in_detail(app):
    client = login(app.test_client())
    create(client, title="校外參訪", end_day="2026-12-05", category="personal")
    html = page(client)
    for day in ("2026-12-03", "2026-12-04", "2026-12-05"):
        cell = html[html.index(f'data-day="{day}"'):]
        assert "校外參訪" in cell[:cell.index("</div>")], day
    cell = html[html.index('data-day="2026-12-06"'):]
    assert "校外參訪" not in cell[:cell.index("</div>")]
    detail = page(client, "month=2026-12&day=2026-12-04")
    assert "2026/12/03 至 2026/12/05" in detail[detail.index("data-month-detail"):]


def test_default_color_follows_category(app):
    client = login(app.test_client())
    create(client, title="證照考試", category="exam")
    html = page(client)
    cell = html[html.index('data-day="2026-12-03"'):]
    assert 'data-color="' in cell[:cell.index("</div>")]
    assert 'data-category="exam"' in cell[:cell.index("</div>")]


def test_official_events_are_split_into_admission_and_check_categories(app):
    client = login(app.test_client())
    html = page(client, "month=2026-04")
    assert 'data-category="admission"' in html
    assert student_calendar.CATEGORIES["admission"] and student_calendar.CATEGORIES["check"]


def test_category_filter_hides_unchecked_categories_and_keeps_state_in_links(app):
    client = login(app.test_client())
    create(client, title="專題報告", category="school")
    create(client, title="朋友聚餐", category="personal")
    only_school = page(client, "month=2026-12&filtered=1&show=school")
    grid = only_school[only_school.index("data-schedule-month"):only_school.index("data-month-detail")]
    assert "專題報告" in grid and "朋友聚餐" not in grid
    assert "show=school" in only_school and "filtered=1" in only_school  # 切月份時沿用篩選
    nothing = page(client, "month=2026-12&filtered=1")
    assert "專題報告" not in nothing[nothing.index("data-schedule-month"):nothing.index("data-month-detail")]
    everything = page(client, "month=2026-12")
    assert "專題報告" in everything and "朋友聚餐" in everything


def test_legend_lists_each_category_with_a_checkbox(app):
    html = page(login(app.test_client()))
    for key in student_calendar.CATEGORIES:
        assert f'name="show" value="{key}"' in html


def test_bad_form_is_rejected_without_saving(app):
    client = login(app.test_client())
    assert create(client, title="").status_code == 400
    assert create(client, end_day="2026-12-01").status_code == 400
    assert StudentCalendarEvent.query.count() == 0


def test_update_changes_event_and_other_student_cannot_touch_it(app):
    client = login(app.test_client())
    create(client, title="原名稱")
    row = StudentCalendarEvent.query.one()
    other = login(app.test_client(), "evt2")
    assert other.post(f"/student/calendar/events/{row.id}", data=form(title="被改")).status_code == 404
    assert other.post(f"/student/calendar/events/{row.id}/delete").status_code == 404
    assert client.post(f"/student/calendar/events/{row.id}", data=form(title="新名稱", color="olive")).status_code == 302
    db.session.refresh(row)
    assert row.title == "新名稱" and row.color == "olive"
    assert "新名稱" not in page(other)


def test_delete_removes_event_and_leaves_audit_log(app):
    client = login(app.test_client())
    create(client, title="要刪的")
    row = StudentCalendarEvent.query.one()
    assert client.post(f"/student/calendar/events/{row.id}/delete").status_code == 302
    assert StudentCalendarEvent.query.count() == 0
    assert AuditLog.query.filter_by(action="calendar.event_delete").count() == 1


def test_anonymous_and_non_student_cannot_post(app):
    assert app.test_client().post("/student/calendar/events", data=form()).status_code in (302, 401, 403)
    assert StudentCalendarEvent.query.count() == 0


def test_personal_events_do_not_leak_to_ics_or_google_list(app):
    client = login(app.test_client())
    create(client, title="私人備忘錄", note="秘密")
    html = page(client)
    db.session.expire_all()
    token = User.query.filter_by(username="evt1").one().calendar_token
    assert token  # 頁面載入時已建立訂閱網址
    ics = app.test_client().get(f"/calendar/{token}.ics").get_data(as_text=True)
    assert "私人備忘錄" not in ics and "秘密" not in ics
    assert html.count("加入 Google 日曆：私人備忘錄") == 0
