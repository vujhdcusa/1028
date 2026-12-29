"""登入頁（2026-11-30 指導老師與使用者決定，取代 11-10 的三頁分開）：所有身分共用 /login，依帳號角色自動分流。
/staff/login 舊網址導回 /login；/admin/login 保留原本的管理員專用頁。

管理員頁：公開頁不放入口、一定要 Authenticator 六位數驗證碼、密碼錯 5 次鎖 15 分鐘、閒置 15 分鐘登出、
可限定只能從學校網路登入（預設不限制，因為目前沒有學校網路）。
"""
import re
import time
from html import unescape

import pytest

from app import create_app
from app.extensions import db
from app.models import AuditLog, SystemSetting, User
from tests.test_school_google_login import FakeGoogleLogin, start

pytestmark = pytest.mark.real_login_routes  # 不讓 conftest 依角色改登入網址

DEMO = [
    {"role": "student", "label": "學生", "username": "stu", "password": "pw", "name": "合成學生"},
    {"role": "teacher", "label": "老師", "username": "teacher", "password": "pw", "name": "合成老師"},
    {"role": "staff", "label": "科辦", "username": "staff", "password": "pw", "name": "合成科辦"},
    {"role": "staff", "label": "主任", "username": "chief", "password": "pw", "name": "合成主任", "job_title": "主任"},
    {"role": "admin", "label": "管理員", "username": "admin", "password": "pw", "name": "合成管理員"},
]


def make_app(show_two_factor=False, **overrides):
    """show_two_factor：管理員「功能開關」裡的雙重驗證是否打開（2026-11-25 起預設隱藏）。"""
    config = {"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True, "WTF_CSRF_ENABLED": False,
              "DEMO_ACCOUNTS": DEMO}
    config.update(overrides)
    app = create_app(config)
    with app.app_context():
        db.create_all()
        for account in DEMO:
            user = User(username=account["username"], display_name=account["name"],
                        role=account["role"], job_title=account.get("job_title"))
            user.set_password("pw")
            db.session.add(user)
        if show_two_factor:
            from app.models import SystemSetting
            db.session.add(SystemSetting(key="show_two_factor", value="1"))
        db.session.commit()
    return app


def post_login(client, path, username, password="pw"):
    return client.post(path, data={"username": username, "password": password})


def outside(client):
    """測試用戶端預設是 127.0.0.1、localhost，等於直接在伺服器電腦上開；12-01 起管理員在那裡不受鎖定。
    要測公開網址的鎖定，就把位址改成外面的。"""
    client.environ_base.update({"REMOTE_ADDR": "203.0.113.7"})
    return client


def logged_in_role(client):
    with client.session_transaction() as sess:
        user_id = sess.get("user_id")
    if not user_id:
        return None
    return db.session.get(User, user_id).role


# ---------- 頁面內容 ----------

def test_demo_login_preserves_autobiography_return_path():
    client = make_app().test_client()
    target = "/student/autobiography?program_id=3&redo=1"
    protected = client.get(target)
    assert protected.status_code == 401
    login_link = re.search(r'href="(/login\?next=[^"]+)"', protected.get_data(as_text=True))
    assert login_link is not None
    html = client.get(unescape(login_link.group(1))).get_data(as_text=True)
    form = html.split('id="demo-login-title"', 1)[1]
    assert 'name="next" value="/student/autobiography?program_id=3&amp;redo=1"' in form
    response = client.post("/login", data={"username": "stu", "password": "pw", "next": target})
    assert response.location == target


def test_one_login_page_for_every_role_without_choosing():
    html = make_app().test_client().get("/login").get_data(as_text=True)
    assert "<h2>登入</h2>" in html and "學生登入" not in html and "老師與科辦人員請到" not in html
    assert 'href="/staff/login"' not in html and "/admin/login" not in html
    assert "<details" in html and 'name="password"' in html.split("<details", 1)[1]
    demo = html.split('id="demo-login-title"', 1)[1]
    for username in ("stu", "teacher", "staff", "chief", "admin"):
        assert f'name="username" value="{username}"' in demo


def test_old_staff_login_address_leads_to_the_single_page():
    client = make_app().test_client()
    response = client.get("/staff/login?next=/teacher/dashboard")
    assert response.status_code == 302 and response.location == "/login?next=/teacher/dashboard"
    post_login(client, "/staff/login", "teacher")  # 舊分頁送出的表單仍能登入
    assert client.get("/teacher/dashboard").status_code == 200


def test_home_cover_has_no_center_login_but_top_bar_login():
    # 11-30 晚使用者：拿掉封面正中央的大登入鈕；右上角頂端列仍有「登入」，只有一個入口、不分身分
    html = make_app().test_client().get("/").get_data(as_text=True)
    assert "老師、科辦登入" not in html and "學生登入" not in html and "/staff/login" not in html
    assert 'class="film__login"' not in html and "film__login-main" not in html
    assert 'class="button button--small" href="/login">登入' in html


def test_single_page_has_one_google_button_that_does_not_ask_who():
    from urllib.parse import parse_qs, urlparse
    app = make_app(GOOGLE_OAUTH_CLIENT_ID="id", GOOGLE_OAUTH_CLIENT_SECRET="s",
                   GOOGLE_LOGIN_REDIRECT_URI="http://localhost/auth/google/callback")
    client = app.test_client()
    html = client.get("/login").get_data(as_text=True)
    assert html.count('href="/auth/google') == 1 and "who=" not in html
    params = parse_qs(urlparse(client.get("/auth/google").location).query)
    assert params["hd"] == ["*"]  # 學生與教職員兩個學校網域都能選，系統再依信箱判斷


def test_admin_page_is_separate_and_not_linked_from_home():
    client = make_app().test_client()
    html = client.get("/admin/login").get_data(as_text=True)
    assert "管理員登入" in html and "Google" not in html
    assert "/admin/login" not in client.get("/").get_data(as_text=True)


def test_google_ready_login_fold_says_google_failed_not_no_school_account():
    """12-01 使用者：「沒有學校帳號？」改成「Google 沒辦法一鍵登入？」，有學校帳號但 Google 登不進去的人也知道用帳密。"""
    client = make_app(GOOGLE_OAUTH_CLIENT_ID="cid", GOOGLE_OAUTH_CLIENT_SECRET="secret",
                      GOOGLE_LOGIN_REDIRECT_URI="http://localhost/auth/google/callback").test_client()
    html = client.get("/login").get_data(as_text=True)
    assert "Google 沒辦法一鍵登入？用帳號密碼登入" in html
    assert "沒有學校帳號" not in html


def test_login_pages_share_one_layout():
    """2026-11-25 測試報告 T02：登入頁與管理員頁同一個版型（頂端玻璃列、左側深色區、卡片），帳密欄同一條規則：
    沒有 Google 可用（測試設定、管理員）就直接展開；管理員頂端列沒有任何連結（11-10 決定不放導覽）。"""
    client = make_app().test_client()
    pages = {path: client.get(path).get_data(as_text=True) for path in ("/login", "/admin/login")}
    for path, html in pages.items():
        assert '<header class="masthead">' in html and 'class="auth__side"' in html and "css/login-pages.css" in html, path
        fold = re.search(r'<details class="auth__fallback[^"]*"[^>]*>', html).group(0)
        assert " open" in fold, path  # Google 沒設定：帳密欄展開
    admin_bar = pages["/admin/login"].split('<header class="masthead">', 1)[1].split("</header>", 1)[0]
    assert "<a " not in admin_bar and "data-pub-prefs" in admin_bar  # 只有標誌與外觀設定


# ---------- 一個登入頁，依帳號角色分流 ----------

@pytest.mark.parametrize(("username", "job_title", "home"), [
    ("stu", None, "/student/"),
    ("teacher", None, "/teacher/dashboard"),
    ("staff", "科助", "/staff/dashboard"),
    ("chief", "主任", "/staff/dashboard"),
    ("admin", None, "/admin/dashboard"),
])
def test_login_sends_each_role_to_its_own_home(username, job_title, home):
    app = make_app()
    client = app.test_client()
    response = post_login(client, "/login", username)
    assert response.status_code == 302 and response.location.startswith(home)
    with app.app_context():
        assert logged_in_role(client) == User.query.filter_by(username=username).one().role


def test_admin_page_still_only_accepts_admin():
    app = make_app()
    with app.app_context():
        for username in ("stu", "teacher"):
            client = app.test_client()
            response = post_login(client, "/admin/login", username)
            assert response.status_code == 401 and logged_in_role(client) is None


def test_admin_login_always_requires_authenticator_when_enabled():
    app = make_app(ADMIN_TWO_FACTOR_REQUIRED=True, show_two_factor=True)
    client = app.test_client()
    response = post_login(client, "/admin/login", "admin")
    assert response.status_code == 302 and "/login/two-factor" in response.location
    with app.app_context():
        assert logged_in_role(client) is None  # 還沒過第二步


def test_admin_cannot_use_google_even_with_staff_email():
    google = FakeGoogleLogin({"sub": "g-admin", "email": "admin@ukn.edu.tw", "email_verified": True, "hd": "ukn.edu.tw"})
    app = make_app(GOOGLE_OAUTH_CLIENT_ID="id", GOOGLE_OAUTH_CLIENT_SECRET="s",
                   GOOGLE_LOGIN_REDIRECT_URI="http://localhost/auth/google/callback", GOOGLE_LOGIN_CLIENT=google)
    with app.app_context():
        User.query.filter_by(username="admin").one().email = "admin@ukn.edu.tw"
        db.session.commit()
        client = app.test_client()
        state = start(client)
        response = client.get(f"/auth/google/callback?state={state}&code=c")
        assert response.status_code == 403 and logged_in_role(client) is None


# ---------- 單一登入頁上的管理員保護 ----------

def _answer(response):
    """回應裡看得到的結果：狀態碼與提示文字。用來確認管理員帳號和不存在的帳號分不出來。"""
    alert = re.search(r'<p class="alert[^"]*" role="alert">(.*?)</p>', response.get_data(as_text=True), re.S)
    return response.status_code, alert.group(1).strip() if alert else None


def test_single_page_admin_needs_second_step():
    app = make_app(ADMIN_TWO_FACTOR_REQUIRED=True)
    client = app.test_client()
    response = post_login(client, "/login", "admin")
    assert response.status_code == 302 and "/login/two-factor" in response.location
    with app.app_context():
        assert logged_in_role(client) is None


def test_single_page_locks_admin_without_telling_the_account_exists():
    app = make_app()
    client = outside(app.test_client())
    nobody = app.test_client()
    other_ip = {"REMOTE_ADDR": "10.1.1.1"}
    for _ in range(7):
        admin_answer = _answer(post_login(client, "/login", "admin", "wrong"))
        nobody_answer = _answer(nobody.post("/login", data={"username": "nobody", "password": "wrong"},
                                            environ_base=other_ip))
        assert admin_answer == nobody_answer == (401, "帳號或密碼錯誤")
    assert _answer(post_login(client, "/login", "admin")) == (401, "帳號或密碼錯誤")  # 鎖住了，密碼對也進不去
    assert post_login(client, "/admin/login", "admin").status_code == 429  # 管理員頁也一樣鎖著
    with app.app_context():
        assert logged_in_role(client) is None
        assert AuditLog.query.filter_by(action="admin.login_failed").count() == 5
        assert AuditLog.query.filter_by(action="account.locked").count() == 1


def test_lock_made_on_admin_page_also_applies_to_the_single_page():
    app = make_app()
    client = outside(app.test_client())
    for _ in range(5):
        post_login(client, "/admin/login", "admin", "wrong")
    assert _answer(post_login(client, "/login", "admin")) == (401, "帳號或密碼錯誤")
    with app.app_context():
        assert logged_in_role(client) is None
    other = app.test_client()
    post_login(other, "/login", "teacher")  # 其他身分不受管理員鎖定影響
    with app.app_context():
        assert logged_in_role(other) == "teacher"


@pytest.mark.parametrize("username", ["admin", "stu", "nobody"])
def test_single_page_ip_block_counts_every_account_the_same(username):
    app = make_app()
    client = outside(app.test_client())
    for _ in range(30):
        assert _answer(post_login(client, "/login", username, "wrong")) == (401, "帳號或密碼錯誤")
    assert post_login(client, "/login", username, "wrong").status_code == 429


def test_single_page_keeps_school_network_rule_for_admin():
    app = make_app()
    with app.app_context():
        db.session.add(SystemSetting(key="admin_allowed_networks", value="10.0.0.0/8"))
        db.session.commit()
    client = app.test_client()
    assert 'name="username" value="admin"' not in client.get("/login").get_data(as_text=True)
    assert _answer(post_login(client, "/login", "admin")) == (401, "帳號或密碼錯誤")
    assert _answer(post_login(client, "/login", "admin", "wrong")) == (401, "帳號或密碼錯誤")
    with app.app_context():
        assert logged_in_role(client) is None
    post_login(client, "/login", "stu")  # 網段限制只管管理員
    with app.app_context():
        assert logged_in_role(client) == "student"
    inside = app.test_client()
    inside.post("/login", data={"username": "admin", "password": "pw"}, environ_base={"REMOTE_ADDR": "10.2.3.4"})
    with app.app_context():
        assert logged_in_role(inside) == "admin"


# ---------- 管理員頁的保護 ----------

def test_admin_password_locks_after_five_failures():
    app = make_app()
    client = outside(app.test_client())
    for _ in range(4):
        assert post_login(client, "/admin/login", "admin", "wrong").status_code == 401
    assert post_login(client, "/admin/login", "admin", "wrong").status_code == 429  # 第 5 次直接告知已鎖
    response = post_login(client, "/admin/login", "admin")  # 密碼對了也不行
    assert response.status_code == 429 and "15 分鐘" in response.get_data(as_text=True)
    with app.app_context():
        assert logged_in_role(client) is None
        assert AuditLog.query.filter_by(action="admin.login_failed").count() == 5
        # 15 分鐘後解鎖
        for row in AuditLog.query.filter_by(action="admin.login_failed"):
            row.created_at = row.created_at.replace(year=row.created_at.year - 1)
        db.session.commit()
    post_login(client, "/admin/login", "admin")
    with app.app_context():
        assert logged_in_role(client) == "admin"


def test_admin_is_logged_out_after_fifteen_idle_minutes():
    app = make_app()
    client = app.test_client()
    post_login(client, "/admin/login", "admin")
    assert client.get("/admin/dashboard").status_code == 200
    with client.session_transaction() as sess:
        sess["admin_last_seen"] = time.time() - 16 * 60
    response = client.get("/admin/dashboard")
    assert response.status_code == 401
    assert "/admin/login" in response.get_data(as_text=True)  # 被登出的管理員知道回哪裡登入


def test_teacher_is_not_affected_by_admin_idle_rule():
    app = make_app()
    client = app.test_client()
    post_login(client, "/staff/login", "teacher")
    with client.session_transaction() as sess:
        sess["admin_last_seen"] = time.time() - 60 * 60
    assert client.get("/teacher/dashboard").status_code == 200


def test_school_network_rule_is_off_by_default_and_blocks_when_set():
    app = make_app()
    client = app.test_client()
    post_login(client, "/admin/login", "admin")
    # 不能存一個把自己擋在外面的設定
    response = client.post("/admin/login-security", data={"networks": "10.0.0.0/8"}, follow_redirects=True)
    assert "你現在的位置" in response.get_data(as_text=True)
    response = client.post("/admin/login-security", data={"networks": "127.0.0.1, 10.0.0.0/8"}, follow_redirects=True)
    assert "已儲存" in response.get_data(as_text=True)
    response = client.post("/admin/login-security", data={"networks": "不是網段"}, follow_redirects=True)
    assert "看不懂" in response.get_data(as_text=True)
    with app.app_context():
        SystemSetting.query.filter_by(key="admin_allowed_networks").one().value = "10.0.0.0/8"
        db.session.commit()
        assert AuditLog.query.filter_by(action="admin.login_security").count() == 1
    # 不在學校網路：登入頁擋住、已登入的也被登出
    assert client.get("/admin/dashboard").status_code == 401
    other = app.test_client()
    response = other.get("/admin/login")
    assert response.status_code == 403 and "學校網路" in response.get_data(as_text=True)
    assert post_login(other, "/admin/login", "admin").status_code == 403


def test_logout_returns_every_role_to_the_single_page():
    app = make_app()
    for username in ("stu", "teacher", "admin"):
        client = app.test_client()
        post_login(client, "/login", username)
        assert client.post("/logout").location == "/login"


@pytest.mark.parametrize(("path", "username", "job_title"), [
    ("/login", "stu", None),
    ("/login", "teacher", None),
    ("/login", "staff", "科助"),
    ("/login", "staff", "主任"),
    ("/login", "staff", "副主任"),
    ("/login", "admin", None),
    ("/admin/login", "admin", None),
])
def test_stale_logout_form_can_be_retried_without_dropping_csrf_protection(path, username, job_title):
    app = make_app(TESTING=False, CSRF_ENABLED=True, TWO_FACTOR_REQUIRED=False, ADMIN_TWO_FACTOR_REQUIRED=False)
    if job_title:
        with app.app_context():
            User.query.filter_by(username=username).one().job_title = job_title
            db.session.commit()
    client = app.test_client()
    client.get(path)
    with client.session_transaction() as sess:
        token = sess["csrf_token"]
    response = client.post(path, data={"username": username, "password": "pw", "csrf_token": token})
    assert response.status_code == 302

    failure = client.post("/logout", data={"csrf_token": "stale"})
    assert failure.status_code == 400
    with client.session_transaction() as sess:
        assert sess.get("user_id")
    retry_form = re.search(r'<form[^>]*action="/logout"[^>]*>(?:(?!</form>).)*重新登出', failure.text, re.S)
    assert retry_form
    assert "資料沒有存" not in failure.text
    retry_token = re.search(r'name="csrf_token" value="([^"]+)"', retry_form.group()).group(1)
    result = client.post("/logout", data={"csrf_token": retry_token})
    assert result.status_code == 302 and result.location == "/login"
    with client.session_transaction() as sess:
        assert "user_id" not in sess


def test_static_urls_carry_version_so_browsers_refresh_css(tmp_path):
    """2026-11-13：手機看到舊的選單樣式（瀏覽器快取）；靜態檔網址帶檔案修改時間當版本號。"""
    from app import create_app
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True})
    with app.test_request_context():
        from flask import url_for
        url = url_for("static", filename="css/student-v2/staff.css")
    assert "?v=" in url
    assert app.test_client().get(url).status_code == 200

@pytest.mark.parametrize(("path", "username"), [
    ("/login", "stu"), ("/login", "teacher"),
    ("/login", "chief"), ("/login", "staff"), ("/login", "admin"), ("/admin/login", "admin"),
])
def test_stale_quick_login_can_be_retried_on_same_portal(path, username):
    app = make_app(TESTING=False, CSRF_ENABLED=True, TWO_FACTOR_REQUIRED=False, ADMIN_TWO_FACTOR_REQUIRED=False)
    client = app.test_client()
    client.get(path)
    with client.session_transaction() as sess:
        old_token = sess["csrf_token"]
    data = {"username": username, "password": "pw", "csrf_token": old_token}
    assert client.post(path, data=data).status_code == 302

    retry = client.post(path, data=data)
    assert retry.status_code == 400
    assert "登入頁已過期" in retry.text
    form = re.search(r'<section class="demo-login".*?</section>', retry.text, re.S).group()
    data["csrf_token"] = re.search(r'name="csrf_token" value="([^"]+)"', form).group(1)
    assert data["csrf_token"] != old_token
    assert client.post(path, data=data).status_code == 302


def test_five_demo_accounts_can_switch_in_one_browser_session():
    app = make_app(TESTING=False, CSRF_ENABLED=True, TWO_FACTOR_REQUIRED=False, ADMIN_TWO_FACTOR_REQUIRED=False)
    with app.app_context():
        student = User.query.filter_by(username="stu").one()
        db.session.add(AuditLog(user_id=student.id, action="student.welcome_done"))
        db.session.commit()
    client = app.test_client()
    path = "/login"
    for username, home in (
        ("stu", "/student/dashboard"),
        ("teacher", "/teacher/dashboard"),
        ("chief", "/staff/dashboard"),
        ("staff", "/staff/dashboard"),
        ("admin", "/admin/dashboard"),
    ):
        for _ in range(2):
            assert client.get(path).status_code == 200
            with client.session_transaction() as sess:
                token = sess["csrf_token"]
            result = client.post(path, data={"username": username, "password": "pw", "csrf_token": token})
            assert result.status_code == 302 and result.location == home
            with client.session_transaction() as sess, app.app_context():
                assert db.session.get(User, sess["user_id"]).username == username
            assert client.get(home).status_code == 200
            with client.session_transaction() as sess:
                token = sess["csrf_token"]
            result = client.post("/logout", data={"csrf_token": token})
            assert result.status_code == 302 and result.location == "/login"
            assert client.get(home).status_code == 401


# ---------- 11-26 驗收：學生與教職員頁擋同一個 IP 猜太多次，但不鎖帳號 ----------

def test_student_page_blocks_one_ip_after_many_failures_but_not_the_account():
    app = make_app()
    with app.app_context():
        attacker = app.test_client()
        for _ in range(30):
            assert post_login(attacker, "/login", "stu", "wrong").status_code == 401
        blocked = post_login(attacker, "/login", "stu", "pw")  # 同一個 IP，密碼對了也先擋
        assert blocked.status_code == 429 and "這台電腦" in blocked.get_data(as_text=True)
        other = app.test_client()  # 別台電腦（不同 IP）同一個帳號照樣登入
        response = other.post("/login", data={"username": "stu", "password": "pw"},
                              environ_base={"REMOTE_ADDR": "10.9.9.9"})
        assert response.status_code == 302 and logged_in_role(other) == "student"


def test_staff_page_also_counts_ip_failures():
    app = make_app()
    with app.app_context():
        client = app.test_client()
        for _ in range(30):
            post_login(client, "/staff/login", "teacher", "wrong")
        assert post_login(client, "/staff/login", "teacher").status_code == 429


def test_security_headers_and_cookie_samesite():
    app = make_app()
    response = app.test_client().get("/login")
    assert response.headers["X-Frame-Options"] == "SAMEORIGIN"
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["Referrer-Policy"] == "strict-origin-when-cross-origin"
    assert app.config["SESSION_COOKIE_SAMESITE"] == "Lax"


def test_logged_in_pages_are_not_kept_by_browser_after_logout():
    """12-01 排練時老師發現：登出後按瀏覽器「上一頁」還看得到系統畫面。
    伺服器其實已經擋下（401），是瀏覽器把登入時的畫面留著；登入後的頁面要告訴瀏覽器不要留存。"""
    app = make_app()
    client = app.test_client()
    # 沒登入的公開頁不受影響（可以照常留存，載入比較快）
    assert "no-store" not in client.get("/login").headers.get("Cache-Control", "")
    post_login(client, "/login", "stu")
    page = client.get("/student/welcome")
    assert page.status_code == 200
    assert "no-store" in page.headers.get("Cache-Control", "")
    # 樣式、圖片這類靜態檔不含個人資料，照常留存
    static = client.get("/static/css/admin-fold.css")
    assert static.status_code == 200
    assert "no-store" not in static.headers.get("Cache-Control", "")
    client.post("/logout")
    assert client.get("/student/welcome").status_code == 401
