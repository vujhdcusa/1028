"""導師催辦：從「班上誰需要關心」對預警學生發站內提醒。（僅為測試資料）"""
from datetime import datetime, timedelta, timezone

import pytest

from app.extensions import db
from app.models import AuditLog, ClassAdvisor, Notification, StudentProfile, User
from app.services import teacher_nudge
from tests.test_graduation_case_pages import _user, as_user, pages_app


@pytest.fixture
def app(tmp_path):
    return pages_app(tmp_path)


def _post(client, student_id, **data):
    data.setdefault("csrf_token", "x")
    return client.post(f"/teacher/students/{student_id}/nudge", data=data)


def _ids(app):
    with app.app_context():
        return User.query.filter_by(username="stu").one().id, User.query.filter_by(username="other").one().id


def _nudges(app, student_id):
    with app.app_context():
        return Notification.query.filter(Notification.recipient_id == student_id,
                                         Notification.notify_key.like("nudge:%")).all()


def test_attention_panel_has_nudge_form_with_templates(app):
    page = as_user(app, "tea").get("/teacher/dashboard").get_data(as_text=True)
    assert "data-nudge-form" in page
    assert "提醒" in page


def test_teacher_sends_nudge_with_template_and_extra_sentence(app):
    sid, _ = _ids(app)
    res = _post(as_user(app, "tea"), sid, flag="missing", template="default", note="下週五前補齊就好")
    assert res.status_code == 302
    rows = _nudges(app, sid)
    assert len(rows) == 1
    assert "下週五前補齊就好" in rows[0].message and "導師" in rows[0].message
    assert rows[0].link.startswith("/") and not rows[0].link.startswith("//")
    with app.app_context():
        log = AuditLog.query.filter_by(action="teacher.nudge").one()
        assert log.target_id == rows[0].id and log.detail_json["student_id"] == sid
        assert log.detail_json["flag"] == "missing"


def test_duplicate_same_reason_is_blocked_but_other_reason_allowed(app):
    from app.models import AttendanceSummary
    sid, _ = _ids(app)
    with app.app_context():
        db.session.add(AttendanceSummary(student_id=sid, school_year=115, semester=1, totals={"曠課": 40}))
        db.session.commit()
    tea = as_user(app, "tea")
    assert _post(tea, sid, flag="missing", template="default").status_code == 302
    assert _post(tea, sid, flag="missing", template="default").status_code == 302
    assert len(_nudges(app, sid)) == 1  # 第二次不重複發
    assert _post(tea, sid, flag="absence", template="default").status_code == 302
    assert len(_nudges(app, sid)) == 2


def test_can_send_again_after_window(app):
    sid, _ = _ids(app)
    tea = as_user(app, "tea")
    _post(tea, sid, flag="missing", template="default")
    with app.app_context():
        for note in _nudges(app, sid):
            note = db.session.get(Notification, note.id)
            note.created_at = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=teacher_nudge.WINDOW_DAYS + 1)
        db.session.commit()
    _post(tea, sid, flag="missing", template="default")
    assert len(_nudges(app, sid)) == 2


def test_teacher_cannot_nudge_student_outside_own_class(app):
    _, other = _ids(app)
    with app.app_context():
        profile = StudentProfile.query.filter_by(user_id=other).first()
        if profile is None:
            db.session.add(StudentProfile(user_id=other, student_no="T-OTHER", class_name="五專四乙"))
        else:
            profile.class_name = "五專四乙"
        db.session.commit()
    res = _post(as_user(app, "tea"), other, flag="missing", template="default")
    assert res.status_code == 403
    assert _nudges(app, other) == []


def test_other_roles_cannot_nudge(app):
    sid, _ = _ids(app)
    for who in ("stu", "sta"):
        assert _post(as_user(app, who), sid, flag="missing", template="default").status_code in (302, 403)
    assert _nudges(app, sid) == []


def test_rejects_flag_student_does_not_have_and_long_note(app):
    sid, _ = _ids(app)
    tea = as_user(app, "tea")
    assert _post(tea, sid, flag="absence", template="default").status_code == 400  # 沒有缺曠預警
    assert _post(tea, sid, flag="nonsense", template="default").status_code == 400
    assert _post(tea, sid, flag="inactive", template="default").status_code == 400  # 12-29 拿掉的原因
    assert _post(tea, sid, flag="missing", template="default", note="長" * 81).status_code == 400
    assert _post(tea, sid, flag="missing", template="no-such").status_code == 400
    assert _nudges(app, sid) == []


def test_student_sees_nudge_on_home_and_link_opens_target(app):
    sid, _ = _ids(app)
    _post(as_user(app, "tea"), sid, flag="missing", template="default", note="加油")
    stu = as_user(app, "stu")
    home = stu.get("/student/dashboard").get_data(as_text=True)
    assert "data-teacher-nudge" in home and "加油" in home
    note = _nudges(app, sid)[0]
    res = stu.get(f"/notifications/{note.id}/open")
    assert res.status_code == 302 and res.headers["Location"].startswith("/")
    assert "data-teacher-nudge" not in stu.get("/student/dashboard").get_data(as_text=True)  # 已讀就不再置頂
    assert "加油" in stu.get("/notifications").get_data(as_text=True)


def test_absence_nudge_text_never_contains_absence_numbers(app):
    from app.models import AttendanceSummary
    sid, _ = _ids(app)
    with app.app_context():
        db.session.add(AttendanceSummary(student_id=sid, school_year=115, semester=1, totals={"曠課": 40}))
        db.session.commit()
    assert _post(as_user(app, "tea"), sid, flag="absence", template="default").status_code == 302
    message = _nudges(app, sid)[0].message
    assert "40" not in message and "節" not in message


def test_dashboard_shows_already_nudged_state(app):
    sid, _ = _ids(app)
    tea = as_user(app, "tea")
    _post(tea, sid, flag="missing", template="default")
    page = tea.get("/teacher/dashboard").get_data(as_text=True)
    assert "data-nudged" in page


def test_student_dismisses_nudge_and_teacher_sees_read(app):
    """2026-11-25：首頁提醒按「關閉」＝標已讀、不再置頂，全部通知仍看得到；導師端顯示學生已讀。（僅為測試資料）"""
    sid, _ = _ids(app)
    tea = as_user(app, "tea")
    _post(tea, sid, flag="missing", template="default", note="記得補")
    assert "data-nudge-unread" in tea.get("/teacher/dashboard").get_data(as_text=True)
    note = _nudges(app, sid)[0]
    stu = as_user(app, "stu")
    assert "data-nudge-dismiss" in stu.get("/student/dashboard").get_data(as_text=True)
    res = stu.post(f"/notifications/{note.id}/dismiss", data={"csrf_token": "x"})
    assert res.status_code == 302 and res.headers["Location"].endswith("/student/dashboard")
    assert "data-teacher-nudge" not in stu.get("/student/dashboard").get_data(as_text=True)
    assert "記得補" in stu.get("/notifications").get_data(as_text=True)
    page = tea.get("/teacher/dashboard").get_data(as_text=True)
    assert "data-nudge-read" in page and "data-nudged" in page


def test_cannot_dismiss_someone_elses_nudge(app):
    sid, _ = _ids(app)
    _post(as_user(app, "tea"), sid, flag="missing", template="default")
    note = _nudges(app, sid)[0]
    with app.app_context():
        _user("stu2", "student", "測試學生二")
        db.session.commit()
    assert as_user(app, "stu2").post(f"/notifications/{note.id}/dismiss", data={"csrf_token": "x"}).status_code == 404
    assert _nudges(app, sid)[0].read_at is None
