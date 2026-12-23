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


def test_report_needs_category_and_text_and_has_no_daily_limit(app):
    client = client_for(app, "fake-stu")
    assert client.post("/feedback", data={"category": "", "text": "x"}).status_code == 400
    assert client.post("/feedback", data={"category": "其他", "text": "  "}).status_code == 400
    for _ in range(15):  # 12-24 使用者決定拿掉一天 10 則的上限
        assert client.post("/feedback", data={"category": "其他", "text": "測試"}).status_code == 302
    listing = client_for(app, "fake-admin").get("/admin/feedback").get_data(as_text=True)
    assert "已修好 0" in listing and "待處理 15" in listing  # 四種狀態一直列出來
    app.config["FEEDBACK_DAILY_LIMIT"] = 15  # 要再打開上限時，改設定就好
    blocked = client.post("/feedback", data={"category": "其他", "text": "測試"})
    assert blocked.status_code == 400 and "今天已經回報 15 則" in blocked.get_data(as_text=True)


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


# ---- 12-02 使用者：公開站重開會重建示範資料庫，回報跟著不見；管理員看不到通知、總覽也沒算到 ----

def _fresh_app(tmp_path, log_path):
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True, "UPLOAD_FOLDER": str(tmp_path),
                      "FEEDBACK_LOG_PATH": str(log_path)})
    with app.app_context():
        db.create_all()
        for name, role in (("fake-stu", "student"), ("fake-admin", "admin")):
            user = User(username=name, display_name=name, role=role)
            user.set_password("fake-test-password")
            db.session.add(user)
        db.session.commit()
    return app


def test_reports_survive_demo_database_rebuild(tmp_path):
    log_path = tmp_path / "keep" / "feedback_reports.jsonl"
    first = _fresh_app(tmp_path, log_path)
    client_for(first, "fake-stu").post("/feedback", data={"category": "資料不對", "text": "重開前送的（測試）",
                                                         "page": "/student/dashboard"})
    with first.app_context():
        report_id = AuditLog.query.filter_by(action=feedback.ACTION).one().id
    client_for(first, "fake-admin").post(f"/admin/feedback/{report_id}/status", data={"status": "處理中"})
    assert log_path.is_file()

    # 模擬公開站重開：全新的資料庫，再從檔案還原
    second = _fresh_app(tmp_path, log_path)
    with second.app_context():
        assert feedback.restore_from_file() == 1
        assert feedback.restore_from_file() == 0  # 重複還原不會多一筆
    html = client_for(second, "fake-admin").get("/admin/feedback").get_data(as_text=True)
    assert "重開前送的（測試）" in html and "處理中 1" in html and "fake-stu" in html
    assert "重開前送的（測試）" in client_for(second, "fake-stu").get("/feedback").get_data(as_text=True)


def test_testing_app_without_log_path_writes_no_file(app, tmp_path):
    client_for(app, "fake-stu").post("/feedback", data={"category": "其他", "text": "不寫檔（測試）"})
    with app.app_context():
        assert feedback.log_path() is None


def test_admin_has_bell_and_can_open_feedback_notification(app):
    client_for(app, "fake-stu").post("/feedback", data={"category": "建議", "text": "鈴鐺測試（測試）"})
    admin = client_for(app, "fake-admin")
    html = admin.get("/admin/feedback").get_data(as_text=True)
    assert "data-notif-bell" in html and "1 則未讀通知" in html
    panel = admin.get("/notifications/panel")
    assert panel.status_code == 200 and "使用者回報：建議" in panel.get_data(as_text=True)
    assert admin.get("/notifications").status_code == 200
    with app.app_context():
        note_id = Notification.query.filter_by(link="/admin/feedback").one().id
    opened = admin.get(f"/notifications/{note_id}/open")
    assert opened.status_code == 302 and opened.headers["Location"].endswith("/admin/feedback")


def test_admin_dashboard_counts_unhandled_reports(app):
    admin = client_for(app, "fake-admin")
    client_for(app, "fake-stu").post("/feedback", data={"category": "其他", "text": "待辦測試（測試）"})
    with app.app_context():
        from app.services.admin_todos import admin_todos
        with app.test_request_context():
            card = next(t for t in admin_todos() if t["key"] == "feedback")
        assert card["count"] == 1 and card["href"].endswith("/admin/feedback?status=%E5%BE%85%E8%99%95%E7%90%86")
        report_id = AuditLog.query.filter_by(action=feedback.ACTION).one().id
    admin.post(f"/admin/feedback/{report_id}/status", data={"status": "已修好"})
    with app.app_context(), app.test_request_context():
        from app.services.admin_todos import admin_todos
        assert next(t for t in admin_todos() if t["key"] == "feedback")["count"] == 0


def test_only_admin_sees_link_to_all_reports_on_feedback_page(app):
    # 12-03 使用者：管理員在回報頁找不到哪裡看大家送來的回報
    admin_html = client_for(app, "fake-admin").get("/feedback").get_data(as_text=True)
    assert 'data-feedback-admin-link' in admin_html and 'href="/admin/feedback"' in admin_html
    for name in ("fake-stu", "fake-t"):
        assert "data-feedback-admin-link" not in client_for(app, name).get("/feedback").get_data(as_text=True)
