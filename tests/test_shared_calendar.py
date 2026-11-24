"""行事曆開放給每個角色（老師、科辦、管理員也能新增自己的行程、分類篩選）。（僅為測試資料）"""
import pytest

from app import create_app
from app.extensions import db
from app.models import StudentCalendarEvent, StudentProfile, SystemSetting, User
from app.services import check_dates


@pytest.fixture()
def app():
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True,
                      "WTF_CSRF_ENABLED": False, "TWO_FACTOR_REQUIRED": False})
    with app.app_context():
        db.create_all()
        for name, role in (("tch1", "teacher"), ("tch2", "teacher"), ("stf1", "staff"), ("adm1", "admin"),
                           ("stu1", "student")):
            user = User(username=name, display_name="合成使用者", role=role)
            user.set_password("pw-123456789")
            db.session.add(user)
            db.session.flush()
            if role == "student":
                db.session.add(StudentProfile(user_id=user.id, student_no=name, class_name="資五甲", admission_year=111))
        db.session.add(SystemSetting(key=check_dates.FIRST_KEY, value="2026-12-18"))
        db.session.commit()
        yield app


def client_for(app, name):
    client = app.test_client()
    client.post("/login", data={"username": name, "password": "pw-123456789"})
    return client


def form(**override):
    base = {"title": "導師會議", "day": "2026-12-03", "category": "school"}
    base.update(override)
    return base


@pytest.mark.parametrize("name", ["tch1", "stf1", "adm1"])
def test_every_staff_role_can_open_calendar_and_add_event(app, name):
    client = client_for(app, name)
    html = client.get("/calendar?month=2026-12").get_data(as_text=True)
    assert "data-schedule-month" in html
    for key in ("check", "school", "exam", "personal"):
        assert f'name="show" value="{key}"' in html
    for key in ("admission", "target"):  # 招生與目標校系日期只有學生有
        assert f'name="show" value="{key}"' not in html
    response = client.post("/calendar/events", data=form(title="導師會議", time="14:00", color="brick"))
    assert response.status_code == 302 and "/calendar" in response.headers["Location"]
    html = client.get("/calendar?month=2026-12").get_data(as_text=True)
    cell = html[html.index('data-day="2026-12-03"'):]
    cell = cell[:cell.index("</div>")]
    assert "導師會議" in cell and 'data-color="brick"' in cell and "14:00" in cell


def test_graduation_check_date_is_shown_to_everyone(app):
    html = client_for(app, "tch1").get("/calendar?month=2026-12").get_data(as_text=True)
    cell = html[html.index('data-day="2026-12-18"'):]
    assert 'data-category="check"' in cell[:cell.index("</div>")]


def test_events_are_private_per_user_and_deletable_only_by_owner(app):
    owner = client_for(app, "tch1")
    owner.post("/calendar/events", data=form())
    row = StudentCalendarEvent.query.one()
    other = client_for(app, "tch2")
    assert "導師會議" not in other.get("/calendar?month=2026-12").get_data(as_text=True)
    assert other.post(f"/calendar/events/{row.id}/delete").status_code == 404
    assert other.post(f"/calendar/events/{row.id}", data=form(title="被改")).status_code == 404
    assert owner.post(f"/calendar/events/{row.id}", data=form(title="改名")).status_code == 302
    assert owner.post(f"/calendar/events/{row.id}/delete").status_code == 302
    assert StudentCalendarEvent.query.count() == 0


def test_bad_input_rejected_and_anonymous_blocked(app):
    owner = client_for(app, "stf1")
    assert owner.post("/calendar/events", data=form(title="")).status_code == 400
    assert owner.post("/calendar/events", data=form(end_day="2026-12-01")).status_code == 400
    assert owner.post("/calendar/events", data=form(category="target")).status_code == 400
    anonymous = app.test_client()
    assert anonymous.get("/calendar").status_code in (401, 302)
    assert anonymous.post("/calendar/events", data=form()).status_code in (401, 302)
    assert StudentCalendarEvent.query.count() == 0


def test_student_is_sent_to_the_student_schedule_page(app):
    response = client_for(app, "stu1").get("/calendar?month=2026-12")
    assert response.status_code == 302 and "/student/schedule" in response.headers["Location"]
