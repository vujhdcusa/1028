"""科主任、副主任、科助發布校內公告（2026-11-27 使用者）：可附日期，發布後出現在對象角色的行事曆；下架就消失。（僅為測試資料）"""
import pytest

from app import create_app
from app.extensions import db
from app.models import Announcement, Notification, StudentProfile, User


@pytest.fixture()
def app():
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True,
                      "WTF_CSRF_ENABLED": False, "TWO_FACTOR_REQUIRED": False})
    with app.app_context():
        db.create_all()
        for name, role, title in (("chf1", "staff", "主任"), ("vch1", "staff", "副主任"), ("ast1", "staff", "科助"),
                                  ("tch1", "teacher", None), ("stu1", "student", None), ("adm1", "admin", None)):
            user = User(username=name, display_name="合成使用者", role=role, job_title=title)
            user.set_password("pw-123456789")
            db.session.add(user)
            db.session.flush()
            if role == "student":
                db.session.add(StudentProfile(user_id=user.id, student_no=name, class_name="資五甲", admission_year=111))
        db.session.commit()
        yield app


def login(app, name):
    client = app.test_client()
    client.post("/login", data={"username": name, "password": "pw-123456789"})
    return client


def create_and_publish(client, **override):
    data = {"title": "實習心得繳交", "body": "請交到科辦。", "audience": ["student", "teacher"],
            "event_start": "2026-12-10", "event_end": "2026-12-12"}
    data.update(override)
    response = client.post("/staff/announcements/new", data=data)
    assert response.status_code == 302, response.get_data(as_text=True)[:300]
    row = Announcement.query.order_by(Announcement.id.desc()).first()
    client.post(f"/staff/announcements/{row.id}/edit", data={**data, "action": "publish"})
    return db.session.get(Announcement, row.id)


@pytest.mark.parametrize("name", ["chf1", "vch1", "ast1"])
def test_chief_vice_chief_and_assistant_can_publish_dated_announcement(app, name):
    row = create_and_publish(login(app, name))
    assert row.status == "published" and row.kind == "dept"
    assert str(row.event_start) == "2026-12-10" and str(row.event_end) == "2026-12-12"
    messages = [n.message for n in Notification.query.all()]
    assert messages and all(m.startswith("校內公告：") for m in messages)


@pytest.mark.parametrize("name", ["tch1", "stu1"])
def test_others_cannot_open_chief_announcement_pages(app, name):
    assert login(app, name).get("/staff/announcements").status_code in (302, 403, 404)


def test_dated_announcement_shows_on_audience_calendars_only(app):
    create_and_publish(login(app, "chf1"))
    teacher = login(app, "tch1").get("/calendar?month=2026-12").get_data(as_text=True)
    assert "校內公告：實習心得繳交" in teacher
    student = login(app, "stu1").get("/student/schedule?month=2026-12").get_data(as_text=True)
    assert "校內公告：實習心得繳交" in student
    staff = login(app, "ast1").get("/calendar?month=2026-12").get_data(as_text=True)
    assert "實習心得繳交" not in staff  # 對象沒勾科辦


def test_withdrawn_announcement_leaves_calendar(app):
    chief = login(app, "chf1")
    row = create_and_publish(chief)
    chief.post(f"/staff/announcements/{row.id}/withdraw")
    assert "實習心得繳交" not in login(app, "tch1").get("/calendar?month=2026-12").get_data(as_text=True)


def test_announcement_without_date_is_not_on_calendar_and_bad_dates_rejected(app):
    chief = login(app, "chf1")
    create_and_publish(chief, title="沒有日期的公告", event_start="", event_end="")
    assert "沒有日期的公告" not in login(app, "tch1").get("/calendar?month=2026-12").get_data(as_text=True)
    bad = chief.post("/staff/announcements/new", data={"title": "日期錯", "audience": ["teacher"],
                                                       "event_start": "2026-12-10", "event_end": "2026-12-01"})
    assert bad.status_code == 200 and "結束日期" in bad.get_data(as_text=True)


def test_chief_sees_menu_entry(app):
    assert "/staff/announcements" in login(app, "chf1").get("/staff/dashboard").get_data(as_text=True)


def test_filter_menu_lists_school_notice_for_staff_and_student(app):
    assert 'value="notice"' in login(app, "tch1").get("/calendar?month=2026-12").get_data(as_text=True)
    assert 'value="notice"' in login(app, "stu1").get("/student/schedule?month=2026-12").get_data(as_text=True)
