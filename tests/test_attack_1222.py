"""12-22 攻擊測試抓到、已修正的漏洞，各留一個測試防止再出現。全部是合成假資料，不連線。"""
import re

from flask import Flask
from flask.sessions import SecureCookieSessionInterface

from app import create_app
from app.config import Config
from app.extensions import db
from app.models import AuditLog, StudentProfile, User
from app.services import ai_privacy

PASSWORD = "oldpass1234"


def make_app(live=False, **extra):
    """live=True：建好之後關掉測試模式，驗證權杖與登入指紋照正式站的規則檢查。"""
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True,
                      "TWO_FACTOR_REQUIRED": False, **extra})
    with app.app_context():
        db.create_all()
        user = User(username="111534999", display_name="合成學生", role="student")
        user.set_password(PASSWORD)
        db.session.add(user)
        db.session.flush()
        db.session.add(StudentProfile(user_id=user.id, student_no="111534999", class_name="資五甲"))
        db.session.commit()
    if live:
        app.testing = False
    return app


def token_of(client):
    page = client.get("/login").get_data(as_text=True)
    return re.search(r'name="csrf_token" value="([^"]+)"', page).group(1)


def forged_cookie(app, key, data):
    fake = Flask("forged")
    fake.secret_key = key
    return SecureCookieSessionInterface().get_signing_serializer(fake).dumps(data)


def test_secret_key_is_never_the_public_default():
    assert Config.SECRET_KEY and Config.SECRET_KEY != "dev-secret-key" and len(Config.SECRET_KEY) >= 32


def test_session_without_fingerprint_is_rejected():
    """就算簽章是對的，沒有密碼指紋的 session 也不算登入（以前會自動補上後放行）。"""
    app = make_app(live=True)
    client = app.test_client()
    cookie = forged_cookie(app, app.config["SECRET_KEY"], {"user_id": 1})
    client.set_cookie(app.config.get("SESSION_COOKIE_NAME", "session"), cookie)
    assert client.get("/student/dashboard").status_code in (302, 401)


def test_post_without_any_csrf_token_is_refused():
    """沒有 cookie 也沒有權杖的登入請求（別的網站代送的表單）要擋下。"""
    app = make_app(live=True)
    response = app.test_client().post("/login", data={"username": "111534999", "password": PASSWORD})
    assert response.status_code == 400


def test_login_with_token_still_works():
    app = make_app(live=True)
    client = app.test_client()
    response = client.post("/login", data={"csrf_token": token_of(client), "username": "111534999",
                                           "password": PASSWORD})
    assert response.status_code == 302
    assert client.get("/student/dashboard", follow_redirects=True).status_code == 200


def test_unknown_account_still_checks_a_hash(monkeypatch):
    """帳號不存在時也要算一次雜湊，回應時間才不會洩漏帳號存不存在。"""
    import werkzeug.security
    calls = []
    real = werkzeug.security.check_password_hash
    monkeypatch.setattr(werkzeug.security, "check_password_hash",
                        lambda *args: calls.append(1) or real(*args))
    app = make_app()
    response = app.test_client().post("/login", data={"username": "199999001", "password": "whatever123"})
    assert response.status_code == 401 and calls


def test_failures_are_counted_under_the_stored_username():
    """帳號用資料庫裡的寫法記錄（MySQL 不分大小寫，照打進來的字計數會被換大小寫繞過）。"""
    app = make_app()
    with app.app_context():
        admin = User(username="admin", display_name="合成管理員", role="admin")
        admin.set_password(PASSWORD)
        db.session.add(admin)
        db.session.commit()
    from app.routes import main
    with app.test_request_context("/login", method="POST", data={"username": "admin", "password": "x"}):
        user, username, _ = main._posted_credentials()
        assert user is not None and username == user.username


def test_password_change_lock_survives_cookie_replay():
    """打錯 5 次「目前的密碼」後鎖住；次數記在資料庫，把 cookie 換回舊的也一樣鎖。"""
    app = make_app()
    client = app.test_client()
    assert client.post("/login", data={"username": "111534999", "password": PASSWORD}).status_code == 302
    fresh = app.test_client()  # 另一個瀏覽器（等於重放最初的 cookie：沒有任何錯誤次數）
    assert fresh.post("/login", data={"username": "111534999", "password": PASSWORD}).status_code == 302
    wrong = {"current_password": "not-the-password", "new_password": "Garden2026walk",
             "confirm_password": "Garden2026walk"}
    for _ in range(5):
        assert client.post("/account/password", data=wrong).status_code == 400
    assert fresh.post("/account/password", data=wrong).status_code == 429
    with app.app_context():
        assert AuditLog.query.filter_by(action="user.password_change_failed").count() == 5


def test_password_page_next_rejects_tab_trick():
    from app.services.flow import safe_next
    assert safe_next("/\t/evil.example") is None
    assert safe_next("/student/dashboard") == "/student/dashboard"


def test_attendance_filter_cannot_be_dodged_with_spaces():
    for text in ("我這學期缺 曠 3次", "缺\u200b曠", "請　假兩天", "遲 到"):
        assert ai_privacy.outbound_payload(text) == "[已省略敏感內容]", text
    assert ai_privacy.outbound_payload("參加程式競賽得到佳作") == "參加程式競賽得到佳作"


def test_document_text_drops_attendance_lines_before_ai():
    text = "113-1 嘉獎一次 熱心服務\n缺 曠 5 節\n小功一次 競賽得名"
    cleaned = ai_privacy.outbound_document(text)
    assert "缺" not in cleaned and "嘉獎一次" in cleaned and "小功一次" in cleaned


def test_generate_json_sends_documents_through_the_attendance_filter(tmp_path, monkeypatch):
    from app.services import ai_gateway
    app = make_app()
    sent = {}
    monkeypatch.setattr(ai_gateway, "document_text", lambda path: "嘉獎一次\n曠課 3 節\n地址：新北市板橋區文化路一段1號")
    monkeypatch.setattr(ai_gateway, "order", lambda: ["gemini"])
    monkeypatch.setattr(ai_gateway, "has_key", lambda name: True)

    def fake(text, schema, *args, **kwargs):
        sent["text"] = text
        return {"rows": []}

    with app.app_context():
        try:
            ai_gateway.generate_json("請整理", {"type": "object"}, documents=["x.pdf"], callers={"gemini": fake})
        except Exception:  # 回傳格式不是這個測試要看的；只看送出去的文字
            pass
    assert "text" in sent and "曠課" not in sent["text"] and "文化路" not in sent["text"] and "嘉獎一次" in sent["text"]


def test_cookie_is_secure_and_hsts_is_sent_over_https():
    app = make_app()
    client = app.test_client()
    secure = client.get("/login", base_url="https://demo.example")
    assert "Secure" in secure.headers.get("Set-Cookie", "")
    assert secure.headers.get("Strict-Transport-Security")
    plain = client.get("/login")
    assert "Secure" not in plain.headers.get("Set-Cookie", "")
    assert plain.headers.get("Strict-Transport-Security") is None
