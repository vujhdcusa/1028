"""回報問題給專題小組（2026-12-01）。全部是假資料，僅為測試資料。"""
import pytest

from app import create_app
from app.extensions import db
from app.models import AuditLog, Notification, User
from app.services import email_notify, feedback


@pytest.fixture
def app(tmp_path):
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True, "UPLOAD_FOLDER": str(tmp_path),
                      "FEEDBACK_EMAIL": "team-a@example.test, team-b@example.test"})
    with app.app_context():
        db.create_all()
        for name, role in (("fake-stu", "student"), ("fake-t", "teacher"), ("fake-admin", "admin")):
            user = User(username=name, display_name=name, role=role,
                        email="admin@example.test" if role == "admin" else None)
            user.set_password("fake-test-password")
            db.session.add(user)
        db.session.commit()
    return app


def client_for(app, username):
    with app.app_context():
        user_id = User.query.filter_by(username=username).one().id
    client = app.test_client()
    with client.session_transaction() as session:
        session["user_id"] = user_id
    return client


@pytest.mark.parametrize("username,page", [("fake-stu", "/student/dashboard"), ("fake-t", "/teacher/dashboard"),
                                           ("fake-admin", "/admin/dashboard")])
def test_every_role_has_envelope_next_to_bell(app, username, page):
    html = client_for(app, username).get(page, follow_redirects=True).get_data(as_text=True)
    assert "data-feedback-link" in html and 'aria-label="回報問題給專題小組"' in html


def test_student_sends_report_admins_notified_and_team_mailed(app, monkeypatch):
    sent = []
    monkeypatch.setattr(email_notify, "deliver", lambda to, subject, body, **kw: sent.append((to, subject, body)) or "sent")
    client = client_for(app, "fake-stu")
    page = client.get("/feedback?from=/student/internship-resume").get_data(as_text=True)
    assert 'name="page" value="/student/internship-resume"' in page
    response = client.post("/feedback", data={"category": "畫面跑掉或看不清楚", "text": "學分格被撐高",
                                               "page": "/student/internship-resume", "width": "828"})
    assert response.status_code == 302 and "sent=" in response.headers["Location"]
    done = client.get(response.headers["Location"]).get_data(as_text=True)
    assert "data-feedback-sent" in done and "學分格被撐高" in done and "待處理" in done
    with app.app_context():
        log = AuditLog.query.filter_by(action=feedback.ACTION).one()
        assert log.detail_json["page"] == "/student/internship-resume" and log.detail_json["width"] == 828
        admin = User.query.filter_by(username="fake-admin").one()
        assert Notification.query.filter_by(recipient_id=admin.id, link="/admin/feedback").count() == 1
    assert [to for to, *_ in sent] == ["admin@example.test", "team-a@example.test", "team-b@example.test"]
    assert "學分格被撐高" in sent[0][2] and "fake-stu" in sent[0][2]


def test_report_needs_category_and_text_and_is_rate_limited(app):
    client = client_for(app, "fake-stu")
    assert client.post("/feedback", data={"category": "", "text": "x"}).status_code == 400
    assert client.post("/feedback", data={"category": "其他", "text": "  "}).status_code == 400
    for _ in range(feedback.DAILY_LIMIT):
        assert client.post("/feedback", data={"category": "其他", "text": "測試"}).status_code == 302
    blocked = client.post("/feedback", data={"category": "其他", "text": "測試"})
    assert blocked.status_code == 400 and "今天已經回報" in blocked.get_data(as_text=True)


def test_admin_lists_reports_and_marks_status(app):
    client_for(app, "fake-t").post("/feedback", data={"category": "建議", "text": "希望可以匯出 PDF", "page": "//evil.example"})
    admin = client_for(app, "fake-admin")
    html = admin.get("/admin/feedback").get_data(as_text=True)
    assert "希望可以匯出 PDF" in html and "導師" in html and "沒有帶到" in html  # 站外網址不收
    with app.app_context():
        report_id = AuditLog.query.filter_by(action=feedback.ACTION).one().id
    admin.post(f"/admin/feedback/{report_id}/status", data={"status": "已修好"})
    assert "已修好 1" in admin.get("/admin/feedback").get_data(as_text=True)
    assert client_for(app, "fake-stu").get("/admin/feedback").status_code in (302, 401, 403)
    assert "已修好" in client_for(app, "fake-t").get("/feedback").get_data(as_text=True)
