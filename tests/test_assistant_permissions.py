"""主任開關科助權限：預設維持現狀、後端每個路由強制檢查、切換留紀錄（2026-11-25 W5）。僅為測試資料。"""

import pytest

from app import create_app
from app.extensions import db
from app.models import AuditLog, User
from app.services import assistant_permissions as perms


@pytest.fixture
def setup():
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True, "MIN_REVIEW_GRADE": 1})
    with app.app_context():
        db.create_all()
        for name, role, title in [("chief", "staff", "主任"), ("vice", "staff", "副主任"), ("assist", "staff", "科助"),
                                  ("other_staff", "staff", "其他行政人員"), ("admin", "admin", None), ("t1", "teacher", None)]:
            user = User(username=name, display_name=name, role=role, job_title=title)
            user.set_password("pw")
            db.session.add(user)
        db.session.commit()
    return app


def login(app, username):
    client = app.test_client()
    path = "/admin/login" if username == "admin" else "/staff/login"
    assert client.post(path, data={"username": username, "password": "pw"}).status_code == 302
    return client


def turn_off(app, *keys):
    with app.app_context():
        chief = User.query.filter_by(username="chief").first()
        perms.save(chief, {key: False for key in keys})
        db.session.commit()


# 每個開關對應的後端路由：(開關, 方法, 網址)。網址用不存在的編號，打開時會是 404／400，關掉一定是 403。
ROUTES = [
    ("meeting_view", "get", "/staff/meeting"),
    ("meeting_export", "get", "/staff/meeting/export.xlsx"),
    ("grade_overview", "get", "/grade-overview"),
    ("transfer_review", "get", "/staff/transfer-reviews"),
    ("transfer_review", "post", "/staff/transfer-reviews/999/confirm"),
    ("transfer_review", "post", "/staff/transfer-reviews/999/return"),
    ("transfer_credit", "post", "/staff/transfer-students/999/confirm"),
    ("form_manage", "post", "/staff/forms"),
    ("form_manage", "post", "/staff/forms/999"),
    ("form_manage", "post", "/staff/forms/999/versions"),
    ("form_manage", "post", "/staff/forms/999/publish"),
    ("form_category", "post", "/staff/forms/categories"),
    ("form_category", "post", "/staff/forms/categories/999"),
    ("form_sync", "post", "/staff/forms/sync"),
    ("form_sync", "get", "/staff/forms/links"),
    ("form_sync", "post", "/staff/forms/links/check"),
]


def call(client, method, url):
    return getattr(client, method)(url, data={"csrf_token": "x"}) if method == "post" else client.get(url)


def test_defaults_keep_current_behaviour(setup):
    with setup.app_context():
        assistant = User.query.filter_by(username="assist").first()
        assert all(perms.allowed(assistant, item["key"]) for item in perms.PERMISSIONS)
        assert perms.PERMISSIONS and all(item["off_effect"] and item["label"] for item in perms.PERMISSIONS)


def test_default_open_routes_not_forbidden(setup):
    client = login(setup, "assist")
    for key, method, url in ROUTES:
        assert call(client, method, url).status_code != 403, (key, url)


@pytest.mark.parametrize("key,method,url", ROUTES)
def test_off_means_403_for_assistant_but_not_chief(setup, key, method, url):
    turn_off(setup, key)
    assert call(login(setup, "assist"), method, url).status_code == 403
    for name in ("chief", "vice"):
        assert call(login(setup, name), method, url).status_code != 403, (name, url)


def test_off_applies_to_other_staff_on_open_routes(setup):
    turn_off(setup, "grade_overview", "form_manage")
    other = login(setup, "other_staff")
    assert other.get("/grade-overview").status_code == 403
    assert other.post("/staff/forms", data={}).status_code == 403


def test_admin_not_affected(setup):
    turn_off(setup, "grade_overview", "form_sync")
    admin = login(setup, "admin")
    assert admin.get("/grade-overview").status_code == 200
    assert admin.get("/staff/forms/links").status_code == 200


def test_meeting_export_needs_view_too(setup):
    turn_off(setup, "meeting_view")
    assert login(setup, "assist").get("/staff/meeting/export.xlsx").status_code == 403


def test_permission_page_chief_only(setup):
    for name in ("assist", "other_staff"):
        client = login(setup, name)
        assert client.get("/staff/assistant-permissions").status_code == 403
        assert client.post("/staff/assistant-permissions", data={"meeting_view": "1"}).status_code == 403
    for name in ("chief", "vice"):
        page = login(setup, name).get("/staff/assistant-permissions")
        assert page.status_code == 200
        html = page.get_data(as_text=True)
        for item in perms.PERMISSIONS:
            assert item["label"] in html and item["off_effect"] in html
    assert login(setup, "t1").get("/staff/assistant-permissions").status_code in (302, 403)


def test_save_form_switches_and_logs(setup):
    client = login(setup, "chief")
    # 只勾選三項：其餘視為關閉
    data = {"meeting_view": "1", "form_manage": "1", "transfer_review": "1"}
    resp = client.post("/staff/assistant-permissions", data=data, follow_redirects=False)
    assert resp.status_code == 302
    with setup.app_context():
        assistant = User.query.filter_by(username="assist").first()
        assert perms.allowed(assistant, "meeting_view") and not perms.allowed(assistant, "grade_overview")
        logs = AuditLog.query.filter_by(action="staff.assistant_permission").all()
        changed = {log.detail_json["key"]: log.detail_json for log in logs}
        assert "grade_overview" in changed and changed["grade_overview"]["to"] is False and changed["grade_overview"]["from"] is True
        assert "meeting_view" not in changed  # 沒變的不記
        count = len(logs)
    client.post("/staff/assistant-permissions", data=data)
    with setup.app_context():
        assert AuditLog.query.filter_by(action="staff.assistant_permission").count() == count


def test_audit_label_exists():
    from app.services import audit_service
    assert audit_service.label("staff.assistant_permission") != "staff.assistant_permission"


def test_nav_and_buttons_follow_switches(setup):
    turn_off(setup, "grade_overview", "meeting_view", "form_sync", "form_manage", "form_category")
    html = login(setup, "assist").get("/forms").get_data(as_text=True)
    assert "年級總覽" not in html and "達成率與預警" not in html and "科助權限" not in html
    page = login(setup, "assist").get("/staff/forms").get_data(as_text=True)
    assert "從學校網站更新表單" not in page and "新增分類" not in page and 'action="/staff/forms"' not in page
    chief_html = login(setup, "chief").get("/forms").get_data(as_text=True)
    assert "科助權限" in chief_html and "年級總覽" in chief_html
