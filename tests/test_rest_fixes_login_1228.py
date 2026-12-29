"""12-28 大測試 X-01：登出後舊的登入 cookie 要失效（users.session_version 登入版本）。合成假資料，僅為測試資料。"""
import hashlib
import hmac
from pathlib import Path

from app import create_app
from app.extensions import db
from app.models import StudentProfile, User
from app.services import password_policy

ROOT = Path(__file__).resolve().parents[1]
PASSWORD = "oldpass1234"
NEW = "Garden2026walk"
PAGE = "/account/password"  # 任何角色登入後都能開的頁面


def make_app():
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True,
                      "WTF_CSRF_ENABLED": False, "TWO_FACTOR_REQUIRED": False})
    with app.app_context():
        db.create_all()
        for username, name in (("111534999", "合成學生甲"), ("111534998", "合成學生乙")):
            user = User(username=username, display_name=name, role="student")
            user.set_password(PASSWORD)
            db.session.add(user)
            db.session.flush()
            db.session.add(StudentProfile(user_id=user.id, student_no=username, class_name="資五甲"))
        db.session.commit()
    return app


def login(app, username="111534999", password=PASSWORD):
    client = app.test_client()
    assert client.post("/login", data={"username": username, "password": password}).status_code == 302
    return client


def cookie_of(app, client):
    return client.get_cookie(app.config.get("SESSION_COOKIE_NAME", "session")).value


def replay(app, value):
    """用記下來的 cookie 值，從另一個瀏覽器直接開登入後的頁面。"""
    other = app.test_client()
    other.set_cookie(app.config.get("SESSION_COOKIE_NAME", "session"), value)
    return other.get(PAGE)


def version_of(app, username="111534999"):
    with app.app_context():
        return User.query.filter_by(username=username).one().session_version


def test_old_cookie_fails_after_logout():
    app = make_app()
    client = login(app)
    stolen = cookie_of(app, client)
    assert replay(app, stolen).status_code == 200  # 登出前：記下來的 cookie 可以用
    assert client.post("/logout").status_code == 302
    assert version_of(app) == 1
    assert replay(app, stolen).status_code != 200  # 登出後：同一張 cookie 被擋
    assert replay(app, stolen).status_code in (302, 401)
    assert client.get(PAGE).status_code in (302, 401)


def test_login_again_after_logout_works():
    app = make_app()
    client = login(app)
    client.post("/logout")
    again = login(app)
    assert again.get(PAGE).status_code == 200
    again.post("/logout")
    assert version_of(app) == 2
    assert login(app).get(PAGE).status_code == 200


def test_version_zero_fingerprint_same_as_before():
    """既有帳號（版本 0）算出來的指紋要和加欄位之前一模一樣，更新程式後已登入的人不會被登出。"""
    app = make_app()
    with app.app_context():
        user = User.query.filter_by(username="111534999").one()
        assert user.session_version == 0
        key = (app.config.get("SECRET_KEY") or "").encode()
        legacy = hmac.new(key, (user.password_hash or "").encode(), hashlib.sha256).hexdigest()[:32]
        assert password_policy.fingerprint(user) == legacy
        user_id = user.id
    client = app.test_client()
    with client.session_transaction() as session:  # 模擬更新程式前發出去的 cookie：只有 user_id 和舊算法的指紋
        session["user_id"] = user_id
        session[password_policy.SESSION_KEY] = legacy
    assert client.get(PAGE).status_code == 200


def test_logout_without_login_changes_nothing():
    app = make_app()
    other = login(app, "111534998")
    assert app.test_client().post("/logout").status_code == 302  # 沒登入的人按登出
    assert version_of(app) == 0 and version_of(app, "111534998") == 0
    assert other.get(PAGE).status_code == 200


def test_logout_only_affects_own_account():
    app = make_app()
    first, second = login(app), login(app, "111534998")
    first.post("/logout")
    assert version_of(app, "111534998") == 0
    assert second.get(PAGE).status_code == 200


def test_replayed_cookie_cannot_logout_others_again():
    """已經失效的舊 cookie 再拿來按登出，不會把本人新的登入也踢掉。"""
    app = make_app()
    client = login(app)
    stolen = cookie_of(app, client)
    client.post("/logout")
    fresh = login(app)
    attacker = app.test_client()
    attacker.set_cookie(app.config.get("SESSION_COOKIE_NAME", "session"), stolen)
    attacker.post("/logout")
    assert version_of(app) == 1
    assert fresh.get(PAGE).status_code == 200


def test_password_change_bumps_version_and_keeps_this_device():
    app = make_app()
    here, elsewhere = login(app), login(app)
    response = here.post("/account/password", data={
        "current_password": PASSWORD, "new_password": NEW, "confirm_password": NEW})
    assert response.status_code == 200
    assert version_of(app) == 1
    assert here.get(PAGE).status_code == 200  # 這台留著
    assert elsewhere.get(PAGE).status_code in (302, 401)  # 其他裝置登出


def test_migration_adds_column_and_single_head():
    from alembic.config import Config
    from alembic.script import ScriptDirectory
    config = Config()
    config.set_main_option("script_location", str(ROOT / "migrations"))
    heads = ScriptDirectory.from_config(config).get_heads()
    assert len(heads) == 1, heads
    text = (ROOT / "migrations" / "versions" / "k20261228b01_user_session_version.py").read_text(encoding="utf-8")
    assert 'down_revision = "k20261228a01"' in text and "session_version" in text


def test_demo_site_adds_column_to_existing_database():
    text = (ROOT / "scripts" / "run_demo.py").read_text(encoding="utf-8")
    assert '("session_version", "INTEGER NOT NULL DEFAULT 0")' in text


def test_existing_database_gets_column_and_old_cookie_still_works(tmp_path):
    """既有資料庫（沒有這個欄位）重開站：補上欄位後帳號版本是 0，之前發出去的 cookie 照常可用，也能重新登入、登出。"""
    import sys
    from sqlalchemy import inspect, text
    sys.path.insert(0, str(ROOT / "scripts"))
    import run_demo
    settings = {"SQLALCHEMY_DATABASE_URI": f"sqlite:///{(tmp_path / 'old.db').as_posix()}", "TESTING": True,
                "SECRET_KEY": "test-only", "WTF_CSRF_ENABLED": False, "TWO_FACTOR_REQUIRED": False}
    app = create_app(settings)
    with app.app_context():
        db.create_all()
        user = User(username="111534999", display_name="合成學生甲", role="student")
        user.set_password(PASSWORD)
        db.session.add(user)
        db.session.flush()
        db.session.add(StudentProfile(user_id=user.id, student_no="111534999", class_name="資五甲"))
        db.session.commit()
    before = cookie_of(app, login(app))
    with app.app_context():
        with db.engine.begin() as connection:
            connection.execute(text("ALTER TABLE users DROP COLUMN session_version"))
        db.engine.dispose()

    reopened = create_app(settings)
    with reopened.app_context():
        assert "session_version" not in {c["name"] for c in inspect(db.engine).get_columns("users")}
        run_demo.add_missing_columns()
        run_demo.add_missing_columns()  # 再開一次站也不會出錯
    assert version_of(reopened) == 0
    assert replay(reopened, before).status_code == 200
    client = login(reopened)
    client.post("/logout")
    assert replay(reopened, before).status_code in (302, 401)
    assert login(reopened).get(PAGE).status_code == 200


def test_admin_and_two_factor_login_again_after_logout():
    """管理員登入頁＋第二步驗證：登出後舊 cookie 失效，重新走完兩步照樣進得去。"""
    import time
    import pyotp
    from app.services import two_factor
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True,
                      "WTF_CSRF_ENABLED": False, "TWO_FACTOR_REQUIRED": True,
                      "ADMIN_TWO_FACTOR_REQUIRED": True})
    with app.app_context():
        db.create_all()
        user = User(username="adm", display_name="合成管理員", role="admin")
        user.set_password(PASSWORD)
        db.session.add(user)
        db.session.flush()
        secret = pyotp.random_base32()
        codes = two_factor.enable(user, secret, pyotp.TOTP(secret).at(time.time() - 30))
        db.session.commit()
    old = None
    for code in codes[:2]:  # 用備用碼，不受驗證碼換時間影響
        client = app.test_client()
        assert client.post("/admin/login", data={"username": "adm", "password": PASSWORD}).status_code == 302
        assert client.get("/admin/dashboard").status_code == 401  # 只過第一步還不算登入
        assert client.post("/login/two-factor", data={"code": code}).status_code == 302
        assert client.get("/admin/dashboard").status_code == 200
        if old:
            assert replay(app, old).status_code in (302, 401)
        old = cookie_of(app, client)
        assert client.post("/logout").status_code == 302
    assert version_of(app, "adm") == 2


def test_google_login_again_after_logout():
    from test_school_google_login import school_app, start
    app, _google = school_app()
    app.config["WTF_CSRF_ENABLED"] = False
    old = None
    for _ in range(2):
        client = app.test_client()
        state = start(client)
        assert client.get(f"/auth/google/callback?state={state}&code=test-code").status_code == 302
        assert client.get("/student/welcome").status_code == 200
        if old:
            other = app.test_client()
            other.set_cookie(app.config.get("SESSION_COOKIE_NAME", "session"), old)
            assert other.get("/student/welcome").status_code == 401
        old = cookie_of(app, client)
        assert client.post("/logout").status_code == 302


def test_logout_still_works_when_version_cannot_be_saved(monkeypatch):
    """資料庫一時存不進去：這台照樣登得出去，不會停在錯誤頁。"""
    from sqlalchemy.exc import OperationalError
    app = make_app()
    client = login(app)

    def broken():
        raise OperationalError("UPDATE", {}, Exception("database is locked"))
    monkeypatch.setattr(db.session, "commit", broken)
    assert client.post("/logout").status_code == 302
    monkeypatch.undo()
    assert client.get(PAGE).status_code in (302, 401)


def test_shared_demo_account_logout_does_not_kick_others_but_admin_does():
    """登入頁公開密碼的示範帳號大家共用，一人登出不影響別人；沒有公開密碼的（管理員）照樣失效。"""
    app = make_app()
    app.config["DEMO_ACCOUNTS"] = [{"role": "student", "username": "111534999", "password": PASSWORD},
                                   {"role": "admin", "username": "111534998", "password": None}]
    first, second = login(app), login(app)
    assert first.post("/logout").status_code == 302
    assert first.get(PAGE).status_code in (302, 401)      # 按登出的這台有登出
    assert second.get(PAGE).status_code == 200            # 另一台繼續用
    assert version_of(app) == 0
    a, b = login(app, "111534998"), login(app, "111534998")
    a.post("/logout")
    assert b.get(PAGE).status_code in (302, 401)
    assert version_of(app, "111534998") == 1
