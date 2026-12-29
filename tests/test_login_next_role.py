"""12-02 使用者：管理員頁被登出後改用專五學生帳號登入，被帶回 /admin/maintenance 看到「沒有權限」。
登入後要回去的頁面，這個身分不能看就回自己的首頁。合成假資料。"""
from app import create_app
from app.extensions import db
from app.models import StudentProfile, User

PASSWORD = "Garden2026walk"


def make_app():
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True,
                      "WTF_CSRF_ENABLED": False, "CSRF_ENABLED": False, "TWO_FACTOR_REQUIRED": False})
    with app.app_context():
        db.create_all()
        student = User(username="111534999", display_name="合成學生", role="student")
        teacher = User(username="tea", display_name="合成導師", role="teacher")
        for user in (student, teacher):
            user.set_password(PASSWORD)
            db.session.add(user)
        db.session.flush()
        db.session.add(StudentProfile(user_id=student.id, student_no="111534999", class_name="資五甲"))
        db.session.commit()
    return app


def login_to(app, username, next_path):
    return app.test_client().post("/login", data={"username": username, "password": PASSWORD, "next": next_path})


def test_student_is_not_sent_back_to_admin_page():
    response = login_to(make_app(), "111534999", "/admin/maintenance")
    assert response.status_code == 302 and "/admin/" not in response.headers["Location"]


def test_page_the_role_can_open_is_still_restored():
    app = make_app()
    assert login_to(app, "111534999", "/student/targets").headers["Location"].endswith("/student/targets")
    assert "/admin/" not in login_to(app, "tea", "/admin/maintenance").headers["Location"]


def test_account_with_chinese_is_refused_before_lookup():
    """12-02 使用者：帳號欄打得進「我我燦燦燦」。伺服器先擋下並用中文說明，不算進猜密碼次數。"""
    app = make_app()
    client = app.test_client()
    res = client.post("/login", data={"username": "我我燦燦燦", "password": PASSWORD})
    assert res.status_code == 400 and "只能打英文字母和數字" in res.get_data(as_text=True)
    ok = client.post("/login", data={"username": "111534999", "password": PASSWORD})
    assert ok.status_code == 302


def test_login_page_shows_forgot_link_and_account_rule():
    html = make_app().test_client().get("/login").get_data(as_text=True)
    assert "data-forgot-link" in html and "忘記密碼？用信箱收驗證碼重設" in html
    assert 'pattern="[A-Za-z0-9._@\-]+"' in html and "data-login-account-error" in html


def test_forgot_password_refuses_chinese_account():
    res = make_app().test_client().post("/forgot-password", data={"username": "我我燦燦燦"})
    assert res.status_code == 400 and "只能打英文字母和數字" in res.get_data(as_text=True)


def test_new_password_must_be_keyboard_characters():
    """12-02 使用者：密碼欄打得進中文。設定新密碼時伺服器擋中文、全形字、空白；登入不擋（舊密碼照舊能登入）。"""
    from app.services import password_policy
    assert any("不能有中文" in p for p in password_policy.check("Garden2026五我樹"))
    assert any("不能有中文" in p for p in password_policy.check("Garden 2026walk"))
    assert not any("不能有中文" in p for p in password_policy.check("Garden2026!walk"))


def test_every_page_loads_password_guard_script():
    html = make_app().test_client().get("/login").get_data(as_text=True)
    assert "js/password-ascii.js" in html
