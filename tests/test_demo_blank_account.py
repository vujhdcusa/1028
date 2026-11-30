"""展示站的空白帳號（2026-11-30 使用者決定）：沒有任何資料的學生，報告時從頭示範。僅為測試資料。"""
import runpy
from pathlib import Path

from app import create_app
from app.extensions import db
from app.models import (CredentialRecord, LearningCourseRecord, LearningProfileOutput, Notification, Portfolio,
                        SourceDocument, StudentTarget, User)

BLANK = "111534501"
ROOT = Path(__file__).resolve().parents[1]


def load_demo():
    return runpy.run_path(str(ROOT / "scripts" / "run_demo.py"), run_name="demo_blank_account")


def make_app(tmp_path, demo):
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True, "WTF_CSRF_ENABLED": False,
                      "UPLOAD_FOLDER": str(tmp_path), "DEMO_ACCOUNTS": demo["DEMO_ACCOUNTS"]})
    with app.app_context():
        db.create_all()
        demo["seed"]()
    return app


def data_rows(user_id):
    owned = [(LearningCourseRecord, "student_id"), (CredentialRecord, "student_id"), (Portfolio, "student_id"),
             (StudentTarget, "student_id"), (LearningProfileOutput, "student_id"), (SourceDocument, "owner_id"),
             (Notification, "recipient_id")]
    return {model.__name__: model.query.filter(getattr(model, column) == user_id).count() for model, column in owned}


def test_blank_account_has_no_data_and_logs_in_from_quick_login(tmp_path):
    demo = load_demo()
    app = make_app(tmp_path, demo)
    account = next(item for item in demo["DEMO_ACCOUNTS"] if item["username"] == BLANK)
    assert account["role"] == "student" and account["password"] and "空白帳號" in account["note"]
    assert BLANK[3:6] == "534"

    client = app.test_client()
    assert f'name="username" value="{BLANK}"' in client.get("/login").get_data(as_text=True)
    response = client.post("/login", data={"username": BLANK, "password": account["password"]})
    assert response.status_code == 302 and response.location == "/student/welcome"  # 第一次登入：從歡迎頁開始
    assert client.get("/student/welcome").status_code == 200
    assert client.get("/student/dashboard").status_code == 200
    with app.app_context():
        user = User.query.filter_by(username=BLANK).one()
        assert user.student_profile.student_no == BLANK and user.email is None
        assert set(data_rows(user.id).values()) == {0}, data_rows(user.id)


def test_existing_demo_database_gets_the_blank_account_only_once(tmp_path):
    """公開站沿用既有展示資料庫時不重建：啟動時補上空白帳號，重複啟動不重複建立、不動資料。"""
    demo = load_demo()
    app = make_app(tmp_path, demo)
    with app.app_context():
        before = User.query.count()
        assert demo["ensure_blank_student"]() is False
        db.session.delete(User.query.filter_by(username=BLANK).one().student_profile)
        db.session.delete(User.query.filter_by(username=BLANK).one())
        db.session.commit()
        assert demo["ensure_blank_student"]() is True
        assert User.query.count() == before
        assert User.query.filter_by(username=BLANK).one().check_password(demo["DEMO_PASSWORD"])
