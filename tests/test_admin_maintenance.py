"""系統管理員「系統維護」（2026-12-01 使用者：先做前三塊——貼網址找程式、維護中開關、功能總覽）。僅為測試資料。"""
import pytest

from app import create_app
from app.extensions import db
from app.models import AuditLog, SystemSetting, User

BANNER = "系統正在維護中，請稍後再試"


@pytest.fixture
def app():
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True, "WTF_CSRF_ENABLED": False})
    with app.app_context():
        db.create_all()
        for name, role in [("mt-admin", "admin"), ("mt-teacher", "teacher"), ("mt-staff", "staff"), ("111534901", "student")]:
            user = User(username=name, display_name=f"測試{name}", role=role)
            user.set_password("pw-Test-1234")
            db.session.add(user)
        db.session.commit()
    return app


def login(app, username):
    client = app.test_client()
    client.post("/login", data={"username": username, "password": "pw-Test-1234"})
    return client


def switch(client, on):
    return client.post("/admin/maintenance/switch", data={"on": "1" if on else "0"}, follow_redirects=True)


# ---- 維護中開關 ----

def test_maintenance_is_off_by_default_and_no_banner(app):
    html = login(app, "111534901").get("/student/dashboard", follow_redirects=True).get_data(as_text=True)
    assert BANNER not in html


def test_admin_turns_maintenance_on_and_it_is_saved_and_logged(app):
    admin = login(app, "mt-admin")
    response = switch(admin, True)
    assert response.status_code == 200
    with app.app_context():
        assert SystemSetting.query.filter_by(key="maintenance_mode").one().value == "1"
        log = AuditLog.query.filter_by(action="system.maintenance_switch").one()
        assert log.detail_json == {"from": False, "to": True}


@pytest.mark.parametrize("username,path", [("111534901", "/student/dashboard"), ("mt-teacher", "/teacher/dashboard"),
                                           ("mt-staff", "/staff/dashboard")])
def test_everyone_except_admin_sees_red_banner(app, username, path):
    switch(login(app, "mt-admin"), True)
    html = login(app, username).get(path, follow_redirects=True).get_data(as_text=True)
    assert BANNER in html and "data-maintenance-banner" in html


def test_public_home_shows_banner_when_on(app):
    switch(login(app, "mt-admin"), True)
    html = app.test_client().get("/").get_data(as_text=True)
    assert BANNER in html


def test_non_admin_post_is_blocked_with_503(app):
    switch(login(app, "mt-admin"), True)
    student = login(app, "111534901")
    response = student.post("/account/password", data={"current_password": "pw-Test-1234",
                                                       "new_password": "pw-New-56789", "confirm_password": "pw-New-56789"})
    assert response.status_code == 503
    assert BANNER in response.get_data(as_text=True)
    with app.app_context():  # 密碼沒被改
        assert User.query.filter_by(username="111534901").one().check_password("pw-Test-1234")


def test_json_post_gets_json_503(app):
    switch(login(app, "mt-admin"), True)
    response = login(app, "111534901").post("/nav-prefs", json={"order": []})
    assert response.status_code == 503
    assert response.get_json()["error"] == BANNER


def test_login_still_works_during_maintenance(app):
    switch(login(app, "mt-admin"), True)
    client = app.test_client()
    response = client.post("/login", data={"username": "111534901", "password": "pw-Test-1234"})
    assert response.status_code in (302, 303)


def test_admin_sees_small_notice_not_red_banner_and_can_still_post(app):
    admin = login(app, "mt-admin")
    switch(admin, True)
    html = admin.get("/admin/accounts").get_data(as_text=True)
    assert "data-maintenance-admin-notice" in html and "data-maintenance-banner" not in html
    switch(admin, False)
    with app.app_context():
        assert SystemSetting.query.filter_by(key="maintenance_mode").one().value == "0"
    html = login(app, "111534901").get("/student/dashboard", follow_redirects=True).get_data(as_text=True)
    assert BANNER not in html


@pytest.mark.parametrize("username", ["111534901", "mt-teacher", "mt-staff"])
def test_only_admin_can_open_maintenance_page_or_switch(app, username):
    client = login(app, username)
    assert client.get("/admin/maintenance").status_code in (302, 403)
    assert client.post("/admin/maintenance/switch", data={"on": "1"}).status_code in (302, 403)
    with app.app_context():
        assert SystemSetting.query.filter_by(key="maintenance_mode").first() is None


# ---- 貼網址找程式 ----

def test_locate_by_pasted_public_url_lists_backend_template_and_code(app):
    html = login(app, "mt-admin").get(
        "/admin/maintenance?url=https://anthem-wand-romp.ngrok-free.dev/admin/accounts?page=2").get_data(as_text=True)
    assert "app/routes/admin.py" in html and "accounts" in html
    assert "app/templates/admin_accounts.html" in html
    assert "A-" in html  # 功能編號


def test_locate_url_with_id_matches_the_route(app):
    html = login(app, "mt-admin").get("/admin/maintenance?url=/teacher/students/7").get_data(as_text=True)
    assert "app/routes/teacher.py" in html and "student_detail" in html


def test_locate_unknown_url_says_not_found(app):
    html = login(app, "mt-admin").get("/admin/maintenance?url=/no/such/page").get_data(as_text=True)
    assert "找不到這個網址" in html


# ---- 功能總覽 ----

def test_overview_lists_features_with_codes_and_filters_by_role(app):
    admin = login(app, "mt-admin")
    html = admin.get("/admin/maintenance").get_data(as_text=True)
    assert "匯入獎懲" in html and "S-" in html and "T-" in html
    only_teacher = admin.get("/admin/maintenance?role=T").get_data(as_text=True)
    assert "T-" in only_teacher and "匯入獎懲" not in only_teacher


def test_overview_keyword_search(app):
    html = login(app, "mt-admin").get("/admin/maintenance?q=獎懲").get_data(as_text=True)
    table = html.split('class="data-table maint-table"')[1].split("</table>")[0]  # 側欄也有「帳號管理」，只看功能總覽表
    assert "匯入獎懲" in table and "帳號管理" not in table


def test_admin_sidebar_has_maintenance_entry(app):
    html = login(app, "mt-admin").get("/admin/accounts").get_data(as_text=True)
    assert "系統維護" in html and "/admin/maintenance" in html


def test_backend_link_of_route_with_id_opens_its_code(app):
    """12-02 報告前深度測試（管理員組）：功能總覽「後端程式」那一欄，網址有 <id> 的頁面連結帶空白網址，
    點了只看到空的「貼網址找程式」。改成帶規則本身（例如 /teacher/students/<int:student_id>）也找得到。"""
    admin = login(app, "mt-admin")
    html = admin.get("/admin/maintenance?q=/teacher/students/").get_data(as_text=True)
    table = html.split('class="data-table maint-table"')[1].split("</table>")[0]
    assert "url=#locate" not in table and "url=&" not in table
    found = admin.get("/admin/maintenance?url=/teacher/students/<int:student_id>").get_data(as_text=True)
    assert "student_detail" in found and "找不到這個網址" not in found
