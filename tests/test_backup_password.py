"""只用學校 Google 登入的帳號可以自己設一組備用密碼（2026-11-29）。全部用合成假資料。"""
import pytest

from app import create_app
from app.extensions import db
from app.models import AuditLog, User

NEW = "Backup-pass-2026"


@pytest.fixture()
def app():
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True, "WTF_CSRF_ENABLED": False,
                      "TWO_FACTOR_REQUIRED": False, "SECRET_KEY": "test-backup-password"})
    with app.app_context():
        db.create_all()
        google = User(username="113534950", display_name="測試生（僅為測試資料）", role="student",
                      email="113534950@stu.ukn.edu.tw")
        google.set_unknown_password()
        normal = User(username="113534951", display_name="測試生乙（僅為測試資料）", role="student")
        normal.set_password("Old-pass-2026x")
        db.session.add_all([google, normal])
        db.session.commit()
        yield app


def client_for(app, username):
    client = app.test_client()
    with client.session_transaction() as session:
        user = User.query.filter_by(username=username).one()
        session["user_id"] = user.id
        from app.services import password_policy
        session[password_policy.SESSION_KEY] = password_policy.fingerprint(user)
    return client


def test_unknown_password_account_sets_backup_without_current(app):
    client = client_for(app, "113534950")
    page = client.get("/account/password").get_data(as_text=True)
    assert "data-backup-password-setup" in page and 'name="current_password"' not in page
    client.post("/account/password", data={"new_password": NEW, "confirm_password": NEW})
    user = User.query.filter_by(username="113534950").one()
    assert user.check_password(NEW) and user.password_unset is False
    assert AuditLog.query.filter_by(action="user.password_set").count() == 1


def test_normal_account_still_needs_current_password(app):
    client = client_for(app, "113534951")
    assert 'name="current_password"' in client.get("/account/password").get_data(as_text=True)
    client.post("/account/password", data={"current_password": "", "new_password": NEW, "confirm_password": NEW})
    assert not User.query.filter_by(username="113534951").one().check_password(NEW)


def test_login_redirects_unset_account_to_setup(app, monkeypatch):
    from app.routes import main as main_routes
    monkeypatch.setattr(main_routes, "_welcome_done", lambda user: True)
    with app.test_request_context():
        user = User.query.filter_by(username="113534950").one()
        response = main_routes._complete_login(user)
    assert "/account/password?setup=1" in response.headers["Location"]


def test_switch_off_skips_backup_password_prompt(app, monkeypatch):
    """12-02 使用者：「把這個設成開關功能，放在系統管理員裡」。管理員關掉後，登入與看完歡迎頁都不再帶去設備用密碼。"""
    from app.routes import main as main_routes
    from app.services import feature_switches
    admin = User(username="adm2", display_name="adm2", role="admin")
    admin.set_password("Admin-pass-2026")
    db.session.add(admin)
    db.session.commit()
    assert feature_switches.is_enabled("backup_password_prompt")  # 預設開啟＝和原本一樣
    feature_switches.save("backup_password_prompt", False, admin)
    db.session.commit()
    monkeypatch.setattr(main_routes, "_welcome_done", lambda user: True)
    with app.test_request_context():
        response = main_routes._complete_login(User.query.filter_by(username="113534950").one())
    assert "/account/password" not in response.headers["Location"]
    location = client_for(app, "113534950").post("/student/welcome/done", data={"to": "upload"}).headers["Location"]
    assert "/account/password" not in location
    # 自己到「修改密碼」還是可以設
    assert User.query.filter_by(username="113534950").one().password_unset is True


def test_batch_without_password_marks_unset(app):
    from app.services import student_batch_import as batch
    admin = User(username="adm", display_name="adm", role="admin")
    admin.set_password("Admin-pass-2026")
    db.session.add(admin)
    db.session.commit()
    rows = batch.read_text("113534960\t測試生丙（僅為測試資料）\t五資三忠\t113")
    batch.create_students(admin, rows)
    db.session.commit()
    assert User.query.filter_by(username="113534960").one().password_unset is True


def test_welcome_done_goes_to_backup_password_then_back(app):
    client = client_for(app, "113534950")
    response = client.post("/student/welcome/done", data={"to": "upload"})
    location = response.headers["Location"]
    assert "/account/password?setup=1" in location and "next=" in location
    page = client.get(location).get_data(as_text=True)
    assert "data-setup-later" in page and 'name="next"' in page
    done = client.post("/account/password", data={"new_password": NEW, "confirm_password": NEW,
                                                  "next": "/student/learning-profile/upload"}).get_data(as_text=True)
    assert "data-password-continue" in done and "/student/learning-profile/upload" in done


def test_next_must_be_site_path(app):
    client = client_for(app, "113534950")
    page = client.get("/account/password?setup=1&next=//evil.example").get_data(as_text=True)
    assert "evil.example" not in page


def test_welcome_done_without_unset_keeps_destination(app):
    client = client_for(app, "113534951")
    assert "/account/password" not in client.post("/student/welcome/done", data={"to": "upload"}).headers["Location"]
