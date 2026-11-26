"""主管理員（使用者 2026-11-26）：誰都不能停用它，其他管理員不能幫它重設密碼；
只有主管理員能新增、停用其他管理員或幫他們重設密碼；其他管理員照常管理導師、科辦、學生。僅為測試資料。"""
import pytest

from app import create_app
from app.extensions import db
from app.models import User


@pytest.fixture
def app():
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True, "WTF_CSRF_ENABLED": False})
    with app.app_context():
        db.create_all()
        for name, role in [("admin", "admin"), ("admin2", "admin"), ("admin3", "admin"), ("t1", "teacher")]:
            user = User(username=name, display_name=name, role=role)
            user.set_password("pw-Test-1234")
            db.session.add(user)
        db.session.commit()
    return app


def ids(app):
    with app.app_context():
        return {u.username: u.id for u in User.query.all()}


def login(app, name):
    client = app.test_client()
    assert client.post("/admin/login", data={"username": name, "password": "pw-Test-1234"}).status_code == 302
    return client


def still_works(app, name):
    with app.app_context():
        user = User.query.filter_by(username=name).one()
        return user.is_active and user.check_password("pw-Test-1234")


def test_other_admin_cannot_touch_primary_admin(app):
    i = ids(app)
    client = login(app, "admin2")
    for path in ("reset-password", "toggle-active", "school-email", "job-title"):
        assert client.post(f"/admin/accounts/{i['admin']}/{path}", data={"school_email": "x@ukn.edu.tw"}).status_code == 403, path
    assert still_works(app, "admin")


def test_primary_admin_cannot_be_disabled_even_by_itself(app):
    i = ids(app)
    assert login(app, "admin").post(f"/admin/accounts/{i['admin']}/toggle-active").status_code in (400, 403)
    assert still_works(app, "admin")


def test_only_primary_admin_manages_other_admins(app):
    i = ids(app)
    assert login(app, "admin2").post(f"/admin/accounts/{i['admin3']}/toggle-active").status_code == 403
    assert still_works(app, "admin3")
    assert login(app, "admin").post(f"/admin/accounts/{i['admin3']}/toggle-active").status_code == 302
    with app.app_context():
        assert User.query.filter_by(username="admin3").one().is_active is False


def test_other_admin_still_manages_teachers(app):
    i = ids(app)
    assert login(app, "admin2").post(f"/admin/accounts/{i['t1']}/reset-password").status_code == 302
    with app.app_context():
        assert not User.query.filter_by(username="t1").one().check_password("pw-Test-1234")


def new_admin_form(username):
    return {"role": "admin", "username": username, "display_name": "新管理員", "password": "New-Admin-Pass-9876",
            "password_confirm": "New-Admin-Pass-9876"}


def test_only_primary_admin_can_create_admin_accounts(app):
    login(app, "admin2").post("/admin/accounts/staff", data=new_admin_form("admin9"))
    with app.app_context():
        assert User.query.filter_by(username="admin9").first() is None
    login(app, "admin").post("/admin/accounts/staff", data=new_admin_form("admin8"))
    with app.app_context():
        assert User.query.filter_by(username="admin8", role="admin").first() is not None


def test_page_shows_primary_tag_and_hides_buttons(app):
    other = login(app, "admin2").get("/admin/accounts").get_data(as_text=True)
    assert "data-primary-admin" in other and "主管理員只能本人修改" in other and "只有主管理員能管理" in other
    assert '<option value="admin">' not in other
    primary = login(app, "admin").get("/admin/accounts").get_data(as_text=True)
    assert '<option value="admin">' in primary and "只有主管理員能管理" not in primary


def test_other_admin_can_still_unlock_primary_admin(app):
    i = ids(app)
    response = login(app, "admin2").post(f"/admin/accounts/{i['admin']}/unlock-login")
    assert response.status_code == 302  # 主管理員被鎖住時，要有人能幫它解鎖
