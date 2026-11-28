"""通行金鑰與示範站管理員第二步驗證（2026-11-28，風險評鑑 R1～R5）。

瀏覽器端的金鑰簽章用假物件取代 webauthn 的驗證函式；挑戰值、網域判斷、帳號歸屬都是真的流程。
全部用合成假資料。
"""
import importlib.util
import json
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pyotp
import pytest

from app import create_app
from app.extensions import db
from app.models import AuditLog, SystemSetting, User, UserPasskey
from app.services import passkey, two_factor

REMOTE = {"X-Forwarded-For": "203.0.113.5"}  # 經過 ngrok 的連線一定帶這個標頭


def make_app(uri="sqlite:///:memory:", demo_accounts=True):
    config = {"SQLALCHEMY_DATABASE_URI": uri, "TESTING": True, "WTF_CSRF_ENABLED": False,
              "TWO_FACTOR_REQUIRED": False, "ADMIN_TWO_FACTOR_REQUIRED": True, "SECRET_KEY": "test-passkey"}
    if demo_accounts:
        config["DEMO_ACCOUNTS"] = [
            {"role": "student", "label": "學生", "username": "stu", "password": "pw", "name": "測試學生"},
            {"role": "admin", "label": "管理者", "username": "adm", "password": None, "name": "測試管理者"},
        ]
    app = create_app(config)
    with app.app_context():
        db.create_all()
        for username, role in (("adm", "admin"), ("stu", "student")):
            user = User(username=username, display_name=username, role=role)
            user.set_password("pw")
            db.session.add(user)
        db.session.add(SystemSetting(key="show_two_factor", value="1"))
        db.session.commit()
    return app


@pytest.fixture()
def app():
    return make_app()


def enroll(app, username="adm"):
    with app.app_context():
        user = User.query.filter_by(username=username).one()
        secret = pyotp.random_base32()
        two_factor.enable(user, secret, pyotp.TOTP(secret).now())
        db.session.commit()
    return pyotp.TOTP(secret)


def add_passkey(app, username="adm", credential_id="cred-1", rp_id="localhost"):
    with app.app_context():
        user = User.query.filter_by(username=username).one()
        db.session.add(UserPasskey(user_id=user.id, credential_id=credential_id, public_key="cGs", sign_count=0,
                                   name="測試筆電", rp_id=rp_id))
        db.session.commit()


def logged_in(client):
    with client.session_transaction() as current:
        return current.get("user_id")


def login_admin(client, headers=None):
    return client.post("/admin/login", data={"username": "adm", "password": "pw"}, headers=headers or {})


# ---- R1：示範站管理員也要第二步；快速登入不放管理員密碼 ----

def test_demo_admin_must_pass_second_step(app):
    client = app.test_client()
    response = login_admin(client)
    assert "/login/two-factor" in response.headers["Location"]
    assert not logged_in(client)


def test_hidden_feature_switch_does_not_skip_admin_second_step(app):
    """功能開關預設隱藏雙重驗證（11-25）；11-28 起管理員不受影響，其他角色照舊不要求。"""
    with app.app_context():
        SystemSetting.query.filter_by(key="show_two_factor").delete()
        db.session.commit()
    totp = enroll(app)
    client = app.test_client()
    response = login_admin(client)
    assert "/login/two-factor" in response.headers["Location"] and not logged_in(client)
    assert client.get("/login/two-factor").status_code == 200
    client.post("/login/two-factor", data={"code": totp.at(time.time() + 30)})
    assert logged_in(client)
    assert client.get("/account/two-factor").status_code == 200  # 管理員能管理自己的驗證方式
    student = app.test_client()
    student.post("/login", data={"username": "stu", "password": "pw"})
    assert logged_in(student)


def test_quick_login_lists_students_but_not_admin(app):
    client = app.test_client()
    assert "測試學生" in client.get("/login").get_data(as_text=True)
    admin_page = client.get("/admin/login").get_data(as_text=True)
    assert "測試管理者" not in admin_page and "Demo 快速登入" not in admin_page


# ---- R4：第一次綁定只能在伺服器電腦上做 ----

def test_first_setup_from_public_url_is_blocked(app):
    client = app.test_client()
    login_admin(client, REMOTE)
    response = client.get("/login/two-factor/setup", headers=REMOTE)
    assert response.status_code == 403
    assert "伺服器電腦" in response.get_data(as_text=True)
    with client.session_transaction() as current:
        assert "two_factor_setup_secret" not in current  # 沒有產生要掃描的金鑰
    assert client.get("/login/two-factor/setup").status_code == 302  # 等待中的登入已清掉，要重新登入


def test_first_setup_from_server_computer_is_allowed(app):
    client = app.test_client()
    login_admin(client)
    response = client.get("/login/two-factor/setup")
    assert response.status_code == 200 and "<svg" in response.get_data(as_text=True)


def test_after_first_setup_admin_can_log_in_from_anywhere(app):
    totp = enroll(app)
    client = app.test_client()
    login_admin(client, REMOTE)
    response = client.post("/login/two-factor", data={"code": totp.at(time.time() + 30)}, headers=REMOTE)
    assert response.status_code == 302 and logged_in(client)


# ---- R2、R3：通行金鑰登入 ----

def test_verify_page_offers_passkey_only_when_registered(app):
    enroll(app)
    client = app.test_client()
    login_admin(client)
    assert "用通行金鑰登入" not in client.get("/login/two-factor").get_data(as_text=True)
    add_passkey(app)
    assert "用通行金鑰登入" in client.get("/login/two-factor").get_data(as_text=True)


def test_passkey_login_succeeds_and_is_logged(app, monkeypatch):
    enroll(app)
    add_passkey(app)
    monkeypatch.setattr(passkey, "verify_authentication_response",
                        lambda **kwargs: SimpleNamespace(new_sign_count=5))
    client = app.test_client()
    login_admin(client)
    options = client.post("/login/two-factor/passkey/options")
    assert options.status_code == 200 and options.get_json()["rpId"] == "localhost"
    response = client.post("/login/two-factor/passkey", data={"credential": json.dumps({"id": "cred-1"})})
    assert response.status_code == 302 and logged_in(client)
    with app.app_context():
        key = UserPasskey.query.one()
        assert key.sign_count == 5 and key.last_used_at is not None
        assert AuditLog.query.filter_by(action="passkey.login").count() == 1


def test_passkey_of_another_account_is_rejected(app, monkeypatch):
    enroll(app)
    add_passkey(app)
    add_passkey(app, username="stu", credential_id="cred-stu")
    monkeypatch.setattr(passkey, "verify_authentication_response",
                        lambda **kwargs: SimpleNamespace(new_sign_count=1))
    client = app.test_client()
    login_admin(client)
    client.post("/login/two-factor/passkey/options")
    response = client.post("/login/two-factor/passkey", data={"credential": json.dumps({"id": "cred-stu"})})
    assert response.status_code == 400 and not logged_in(client)
    assert "還可以試" in response.get_data(as_text=True)


def test_passkey_login_without_fresh_challenge_is_rejected(app, monkeypatch):
    enroll(app)
    add_passkey(app)
    monkeypatch.setattr(passkey, "verify_authentication_response",
                        lambda **kwargs: SimpleNamespace(new_sign_count=1))
    client = app.test_client()
    login_admin(client)
    response = client.post("/login/two-factor/passkey", data={"credential": json.dumps({"id": "cred-1"})})
    assert response.status_code == 400 and not logged_in(client)


def test_passkey_for_other_domain_is_not_offered(app):
    enroll(app)
    add_passkey(app, rp_id="example.ngrok-free.dev")
    client = app.test_client()
    login_admin(client)
    response = client.post("/login/two-factor/passkey/options")
    assert response.status_code == 400 and "六位數" in response.get_json()["error"]


def test_ip_address_host_is_refused(app):
    enroll(app)
    add_passkey(app)
    client = app.test_client()
    client.post("http://127.0.0.1/admin/login", data={"username": "adm", "password": "pw"})
    response = client.post("http://127.0.0.1/login/two-factor/passkey/options")
    assert response.status_code == 400 and "localhost" in response.get_json()["error"]


# ---- 新增、移除、重設 ----

def full_login(app, client):
    totp = enroll(app)
    login_admin(client)
    client.post("/login/two-factor", data={"code": totp.at(time.time() + 30)})
    assert logged_in(client)


def test_register_passkey_after_totp(app, monkeypatch):
    client = app.test_client()
    full_login(app, client)
    monkeypatch.setattr(passkey, "verify_registration_response",
                        lambda **kwargs: SimpleNamespace(credential_id=b"new-key", credential_public_key=b"pk",
                                                         sign_count=0))
    options = client.post("/account/two-factor/passkeys/options")
    assert options.status_code == 200 and options.get_json()["rp"]["id"] == "localhost"
    response = client.post("/account/two-factor/passkeys", data={"credential": "{}", "name": "我的筆電"})
    assert "notice=" in response.headers["Location"]
    with app.app_context():
        key = UserPasskey.query.one()
        assert key.name == "我的筆電" and key.rp_id == "localhost"
        assert AuditLog.query.filter_by(action="passkey.add").count() == 1
    page = client.get("/account/two-factor").get_data(as_text=True)
    assert "我的筆電" in page and "新增通行金鑰" in page


def test_cannot_register_passkey_without_totp():
    app = make_app()
    with app.app_context():
        user = User.query.filter_by(username="stu").one()
        with app.test_request_context("/", base_url="http://localhost"):
            with pytest.raises(passkey.PasskeyError):
                passkey.registration_options(user)


def test_remove_passkey(app):
    client = app.test_client()
    full_login(app, client)
    add_passkey(app)
    with app.app_context():
        key_id = UserPasskey.query.one().id
    client.post(f"/account/two-factor/passkeys/{key_id}/remove")
    with app.app_context():
        assert UserPasskey.query.count() == 0
        assert AuditLog.query.filter_by(action="passkey.remove").count() == 1


def test_reset_clears_passkeys_too(app):
    enroll(app)
    add_passkey(app)
    with app.app_context():
        user = User.query.filter_by(username="adm").one()
        two_factor.reset(user, None, reason="cli")
        db.session.commit()
        assert UserPasskey.query.count() == 0 and not user.two_factor_enabled


# ---- R5：展示站重開保留管理員的驗證設定 ----

def load_run_demo():
    path = Path(__file__).resolve().parents[1] / "scripts" / "run_demo.py"
    sys.path.insert(0, str(path.parent))
    spec = importlib.util.spec_from_file_location("run_demo_for_test", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_restart_keeps_admin_second_step(tmp_path):
    run_demo = load_run_demo()
    old_db = tmp_path / "old.db"
    old = make_app(f"sqlite:///{old_db.as_posix()}")
    totp = enroll(old)
    add_passkey(old)
    with old.app_context():
        User.query.filter_by(username="adm").one().username = "admin"  # run_demo 的管理員帳號叫 admin
        db.session.commit()
        db.session.remove()
        db.engine.dispose()
    saved = run_demo.read_admin_security(old_db)
    assert saved and len(saved["user_passkeys"]) == 1 and len(saved["user_backup_codes"]) == 10

    new = make_app(f"sqlite:///{(tmp_path / 'new.db').as_posix()}")
    with new.app_context():
        User.query.filter_by(username="adm").one().username = "admin"  # run_demo 的管理員帳號叫 admin
        db.session.commit()
        assert run_demo.restore_admin_security(saved) is True
        admin = User.query.filter_by(username="admin").one()
        assert admin.two_factor_enabled and UserPasskey.query.filter_by(user_id=admin.id).count() == 1
        assert two_factor.decrypt_secret(admin.two_factor_secret) == totp.secret


def test_read_admin_security_returns_none_without_binding(tmp_path):
    run_demo = load_run_demo()
    old_db = tmp_path / "old.db"
    old = make_app(f"sqlite:///{old_db.as_posix()}")
    with old.app_context():
        db.session.remove()
        db.engine.dispose()
    assert run_demo.read_admin_security(old_db) is None
    assert run_demo.read_admin_security(tmp_path / "missing.db") is None


def test_demo_admin_second_step_switch_defaults_off(monkeypatch):
    """11-29 使用者：通行金鑰還沒實測完先拿出來，展示站管理員照舊走快速登入；.env 設 DEMO_ADMIN_SECOND_STEP=1 才恢復。"""
    monkeypatch.delenv("DEMO_ADMIN_SECOND_STEP", raising=False)
    monkeypatch.delenv("DEMO_ADMIN_PASSWORD", raising=False)
    off = load_run_demo()
    admin = [a for a in off.DEMO_ACCOUNTS if a["role"] == "admin"]
    assert off.ADMIN_SECOND_STEP is False and len(admin) == 1 and admin[0]["password"] == off.DEMO_PASSWORD  # 快速登入有管理員
    monkeypatch.setenv("DEMO_ADMIN_SECOND_STEP", "1")
    on = load_run_demo()
    admin = [a for a in on.DEMO_ACCOUNTS if a["role"] == "admin"]
    assert on.ADMIN_SECOND_STEP is True and admin[0]["password"] is None  # 開了就不放密碼、要第二步


def test_custom_admin_password_never_on_public_login(monkeypatch):
    """2026-11-29 檢視：第二步驗證關著時，.env 設的 DEMO_ADMIN_PASSWORD 不能出現在公開登入頁的快速登入；只在本機列。"""
    monkeypatch.delenv("DEMO_ADMIN_SECOND_STEP", raising=False)
    monkeypatch.setenv("DEMO_ADMIN_PASSWORD", "only-on-server-1129")
    demo = load_run_demo()
    assert all(a["password"] != "only-on-server-1129" for a in demo.DEMO_ACCOUNTS)
    assert [a["password"] for a in demo.DEMO_ACCOUNTS if a["role"] == "admin"] == [None]
    assert demo.local_admin_quick_password() == "only-on-server-1129"
    monkeypatch.setenv("DEMO_ADMIN_SECOND_STEP", "1")
    assert load_run_demo().local_admin_quick_password() is None
    monkeypatch.delenv("DEMO_ADMIN_PASSWORD")
    assert load_run_demo().local_admin_quick_password() == load_run_demo().DEMO_PASSWORD
    monkeypatch.delenv("DEMO_ADMIN_SECOND_STEP")
    assert load_run_demo().local_admin_quick_password() is None  # 公開清單已經有管理員（示範密碼）
