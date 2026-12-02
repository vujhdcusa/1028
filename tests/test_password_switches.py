"""修改密碼、忘記密碼收進管理員的功能開關，預設關（使用者 2026-12-02）。僅為測試資料。"""
import pytest

from app import create_app
from app.config import Config
from app.extensions import db
from app.models import AuditLog, PasswordResetCode, SystemSetting, User
from app.services import feature_switches


@pytest.fixture
def app(monkeypatch):
    # conftest 為了讓原本的密碼測試照舊，把這兩項在測試裡預設開；這個檔要測真正的預設值（關）
    monkeypatch.setattr(Config, "FEATURE_SWITCH_DEFAULTS", {}, raising=False)
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True})
    with app.app_context():
        db.create_all()
        for name, role in (("stu", "student"), ("boss", "admin")):
            user = User(username=name, display_name=name, role=role, email=f"{name}@stu.ukn.edu.tw")
            user.set_password("Passw0rd!x")
            db.session.add(user)
        db.session.commit()
    return app


def _login(app, name):
    client = app.test_client()
    path = "/admin/login" if name == "boss" else "/login"
    client.post(path, data={"username": name, "password": "Passw0rd!x"})
    return client


def _turn_on(app, name):
    with app.app_context():
        db.session.add(SystemSetting(key=feature_switches.SWITCHES[name]["key"], value="1"))
        db.session.commit()


def test_both_are_off_by_default(app):
    with app.app_context():
        assert feature_switches.is_enabled("password_change") is False
        assert feature_switches.is_enabled("forgot_password") is False


def test_student_cannot_open_change_password_when_off(app):
    client = _login(app, "stu")
    page = client.get("/account/password")
    html = page.get_data(as_text=True)
    assert "此功能目前未開放" in html and 'name="new_password"' not in html
    response = client.post("/account/password", data={"current_password": "Passw0rd!x",
                                                      "new_password": "N3wPassw0rd!", "confirm_password": "N3wPassw0rd!"})
    assert "此功能目前未開放" in response.get_data(as_text=True)
    with app.app_context():
        assert User.query.filter_by(username="stu").one().check_password("Passw0rd!x")  # 密碼沒有被改掉


def test_student_menu_has_no_change_password_link_when_off(app):
    client = _login(app, "stu")
    html = client.get("/student", follow_redirects=True).get_data(as_text=True)
    assert "/account/password" not in html
    _turn_on(app, "password_change")
    html = client.get("/student", follow_redirects=True).get_data(as_text=True)
    assert "/account/password" in html


def test_student_can_use_it_after_admin_turns_it_on(app):
    _turn_on(app, "password_change")
    client = _login(app, "stu")
    html = client.get("/account/password").get_data(as_text=True)
    assert "此功能目前未開放" not in html and "修改密碼" in html


def test_forgot_password_is_closed_and_sends_nothing_when_off(app):
    client = app.test_client()
    assert "data-forgot-link" not in client.get("/login").get_data(as_text=True)
    assert "此功能目前未開放" in client.get("/forgot-password").get_data(as_text=True)
    response = client.post("/forgot-password", data={"username": "stu"})
    assert "此功能目前未開放" in response.get_data(as_text=True)
    with app.app_context():
        assert PasswordResetCode.query.count() == 0  # 沒有產生驗證碼，也就不會寄信
        assert AuditLog.query.filter(AuditLog.action.like("password_reset.%")).count() == 0


def test_forgot_password_link_returns_after_admin_turns_it_on(app):
    _turn_on(app, "forgot_password")
    client = app.test_client()
    assert "data-forgot-link" in client.get("/login").get_data(as_text=True)
    assert "此功能目前未開放" not in client.get("/forgot-password").get_data(as_text=True)


def test_both_switches_are_listed_for_admin(app):
    assert {"password_change", "forgot_password"} <= set(feature_switches.SWITCHES)
    for name in ("password_change", "forgot_password"):
        assert len(feature_switches.SWITCHES[name]["on_text"]) <= 34  # 開關頁一句最多 34 字
        assert len(feature_switches.SWITCHES[name]["off_text"]) <= 34
