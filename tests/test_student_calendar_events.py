"""學生行事曆：自己新增行程（分類、顏色、時間、跨天）、依分類篩選、刪除。（僅為測試資料）"""
from datetime import date, datetime, time, timedelta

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
    html = page(client, "month=2027-04")  # 116 學年度招生日程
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
    for key in student_calendar.STUDENT_CATEGORIES:
        assert f'name="show" value="{key}"' in html
    assert 'value="review"' not in html  # 改善建議期限是老師與主任的，學生不列


def test_bad_form_is_rejected_without_saving(app):
    client = login(app.test_client())
    assert create(client, title="").status_code == 302  # 12-02：存不了改成回原頁並保留內容
    assert create(client, end_day="2026-12-01").status_code == 302  # 12-02：存不了改成回原頁並保留內容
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


# ---- 各校自訂日期（招生時程頁最下面，填了就進月曆）----
def add_target(username="evt1", code="X-001"):
    from app.models import AdmissionProgram, StudentTarget
    user = User.query.filter_by(username=username).one()
    program = AdmissionProgram(program_code=code, admission_year=116, school_name="測試科技大學",
                               department_name="資訊管理系", status="published")
    db.session.add(program)
    db.session.flush()
    target = StudentTarget(student_id=user.id, rule_version_id=program.id)
    db.session.add(target)
    db.session.commit()
    return target.id


def add_date(client, target_id, **override):
    data = {"label": "報名截止", "day": "2026-12-10", "time": "17:00"}
    data.update(override)
    return client.post(f"/student/schedule/targets/{target_id}/dates", data=data)


def test_target_date_shows_in_month_and_in_bottom_section(app):
    client = login(app.test_client())
    target_id = add_target()
    response = add_date(client, target_id)
    assert response.status_code == 302 and "month=2026-12" in response.headers["Location"]
    html = page(client, "month=2026-12")
    cell = html[html.index('data-day="2026-12-10"'):]
    cell = cell[:cell.index("</div>")]
    assert "報名截止" in cell and 'data-category="target"' in cell and "17:00" in cell
    bottom = html[html.index('id="my-school-schedules"'):]
    assert "測試科技大學" in bottom and "報名截止" in bottom and "2026/12/10" in bottom
    detail = page(client, "month=2026-12&day=2026-12-10")
    assert "測試科技大學 資訊管理系：報名截止" in detail[detail.index("data-month-detail"):]


def test_target_date_rejects_bad_input_and_foreign_target(app):
    client = login(app.test_client())
    target_id = add_target("evt1", "X-001")
    foreign_id = add_target("evt2", "X-002")
    assert add_date(client, target_id, label=" ").status_code == 302  # 12-02：存不了改成回原頁並保留內容
    assert add_date(client, target_id, day="2026-02-30").status_code == 302  # 12-02：存不了改成回原頁並保留內容
    assert add_date(client, target_id, label="x" * 61).status_code == 302  # 12-02：存不了改成回原頁並保留內容
    assert add_date(client, foreign_id).status_code == 404
    assert StudentCalendarEvent.query.count() == 0


def test_target_date_can_be_deleted_and_is_private(app):
    client = login(app.test_client())
    target_id = add_target()
    add_date(client, target_id)
    row = StudentCalendarEvent.query.one()
    assert row.category == "target" and row.target_id == target_id
    other = login(app.test_client(), "evt2")
    assert other.post(f"/student/calendar/events/{row.id}/delete").status_code == 404
    assert client.post(f"/student/calendar/events/{row.id}/delete").status_code == 302
    assert StudentCalendarEvent.query.count() == 0


def test_target_category_listed_in_filter_and_not_offered_in_personal_form(app):
    client = login(app.test_client())
    html = page(client)
    assert 'name="show" value="target"' in html
    form_html = html[html.index('id="new-calendar-event"'):]
    assert 'value="target"' not in form_html
    with pytest.raises(ValueError):
        student_calendar.fields(form(category="target"))


def test_target_date_supports_end_day_and_note_and_shows_in_detail(app):
    client = login(app.test_client())
    target_id = add_target()
    assert add_date(client, target_id, label="書面審查", day="2026-12-10", end_day="2026-12-12", time="",
                    note="線上上傳").status_code == 302
    html = page(client, "month=2026-12")
    for day in ("2026-12-10", "2026-12-11", "2026-12-12"):
        cell = html[html.index(f'data-day="{day}"'):]
        assert "書面審查" in cell[:cell.index("</div>")], day
    detail = page(client, "month=2026-12&day=2026-12-11")
    block = detail[detail.index("data-month-detail"):]
    assert "2026/12/10 至 2026/12/12" in block and "線上上傳" in block
    assert add_date(client, target_id, end_day="2026-12-01").status_code == 302  # 12-02：存不了改成回原頁並保留內容
    assert add_date(client, target_id, note="x" * 501).status_code == 302  # 12-02：存不了改成回原頁並保留內容


def test_past_days_are_shown_greyed_and_not_clickable(app):
    """12-01 使用者：「如果去年的資料被抓去行事曆哩，應該要能顯示但反白不能點」。"""
    import re
    from datetime import date as _date
    client = login(app.test_client())
    today = _date.today()
    last_month = (today.replace(day=1) - timedelta(days=1)).strftime("%Y-%m")
    next_month = (today.replace(day=28) + timedelta(days=10)).strftime("%Y-%m")
    past_html = page(client, f"month={last_month}")
    cells = re.findall(r'<div class="smonth__cell([^"]*)" role="gridcell" data-day="(\d{4}-\d\d-\d\d)"', past_html)
    in_past_month = [(cls, day) for cls, day in cells if day[:7] == last_month]
    assert in_past_month and all("is-past" in cls for cls, _ in in_past_month)
    assert f'day={in_past_month[0][1]}' not in past_html  # 過去的日子沒有可點的連結
    future_html = page(client, f"month={next_month}")
    future_day = f"{next_month}-15"
    assert f'data-day="{future_day}"' in future_html and f"day={future_day}" in future_html
    assert re.search(r'class="smonth__cell[^"]*is-past[^"]*" role="gridcell" data-day="' + future_day, future_html) is None
