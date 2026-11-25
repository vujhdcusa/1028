"""主任開關導師權限（使用者 2026-11-26）：預設維持現狀、後端強制檢查、畫面入口跟著藏、切換留紀錄、只有主任能設定。僅為測試資料。"""
import pytest

from app import create_app
from app.extensions import db
from app.models import AuditLog, ClassAdvisor, StudentProfile, User
from app.services import teacher_permissions as perms


@pytest.fixture
def app():
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True, "MIN_REVIEW_GRADE": 1})
    with app.app_context():
        db.create_all()
        for name, role, title in [("chief", "staff", "主任"), ("assist", "staff", "科助"), ("t1", "teacher", None),
                                  ("stu", "student", None)]:
            user = User(username=name, display_name=name, role=role, job_title=title)
            user.set_password("pw")
            db.session.add(user)
        db.session.flush()
        t1 = User.query.filter_by(username="t1").one()
        stu = User.query.filter_by(username="stu").one()
        db.session.add(StudentProfile(user_id=stu.id, student_no="DEMO-1", class_name="測試甲班", admission_year=110))
        for year in (114, 115, 116):
            db.session.add(ClassAdvisor(teacher_id=t1.id, class_name="測試甲班", school_year=year))
        db.session.commit()
        app.config["STU_ID"] = stu.id
    return app


STU = {}


def login(app, username):
    STU['id'] = app.config['STU_ID']
    client = app.test_client()
    assert client.post("/staff/login", data={"username": username, "password": "pw"}).status_code == 302
    return client


def turn_off(app, *keys):
    with app.app_context():
        perms.save(User.query.filter_by(username="chief").first(), {key: False for key in keys})
        db.session.commit()


# (開關, 方法, 網址)：網址用不存在的編號，打開時是 404／400／302，關掉一定是 403。
ROUTES = [
    ("class_export", "get", "/teacher/class-overview.xlsx"),
    ("student_summary", "post", "/teacher/students/999/summary"),
    ("remind", "post", "/teacher/students/999/targets/999/remind"),
    ("remind", "post", "/teacher/students/999/nudge"),
    ("term_review", "get", "/teacher/term-review"),
    ("term_review", "post", "/teacher/term-review/generate"),
    ("term_review", "post", "/teacher/term-review/suggestions/999"),
    ("bio_ai", "post", "/teacher/students/999/autobiography/999/assistant-rewrite"),
]


def call(client, method, url):
    from flask import current_app  # noqa: F401
    url = url.replace("/students/999/", f"/students/{STU['id']}/")
    return client.post(url, data={"csrf_token": "x"}) if method == "post" else client.get(url)


def test_default_is_all_on_and_routes_not_forbidden(app):
    with app.app_context():
        assert all(perms.settings().values())
    client = login(app, "t1")
    for _, method, url in ROUTES:
        assert call(client, method, url).status_code != 403, url


@pytest.mark.parametrize("key", sorted({k for k, _, _ in ROUTES}))
def test_turned_off_switch_blocks_backend(app, key):
    turn_off(app, key)
    client = login(app, "t1")
    for k, method, url in ROUTES:
        status = call(client, method, url).status_code
        assert (status == 403) == (k == key), (url, status)


def test_ui_hides_entries_when_off(app):
    client = login(app, "t1")
    assert "匯出 Excel" in client.get("/teacher/roster").get_data(as_text=True)
    assert "學期回顧" in client.get("/teacher/dashboard").get_data(as_text=True)
    turn_off(app, "class_export", "term_review")
    roster = client.get("/teacher/roster").get_data(as_text=True)
    assert "class-overview.xlsx" not in roster
    assert "/teacher/term-review" not in client.get("/teacher/dashboard").get_data(as_text=True)


def test_only_chief_can_open_and_save_and_changes_are_logged(app):
    assert login(app, "assist").get("/staff/teacher-permissions").status_code == 403
    assert login(app, "t1").get("/staff/teacher-permissions").status_code in (302, 401, 403)
    chief = login(app, "chief")
    page = chief.get("/staff/teacher-permissions").get_data(as_text=True)
    assert "導師權限" in page and "匯出班級 Excel" in page and "不能關" in page
    keep_on = {key: "1" for key in perms.KEYS if key != "remind"}
    response = chief.post("/staff/teacher-permissions", data={"csrf_token": "x", **keep_on})
    assert response.status_code == 302
    with app.app_context():
        assert perms.settings()["remind"] is False
        logs = AuditLog.query.filter_by(action="staff.teacher_permission").all()
        assert len(logs) == 1 and logs[0].detail_json["key"] == "remind"
    assert "導師權限" in chief.get("/staff/dashboard").get_data(as_text=True)  # 主任側欄有入口


def test_chief_is_not_limited_by_teacher_switches(app):
    turn_off(app, *perms.KEYS)
    with app.app_context():
        assert perms.allowed(User.query.filter_by(username="chief").first(), "class_export")
