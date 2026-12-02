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
