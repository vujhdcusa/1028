"""12-02 夜間走查修正（F2，伺服器端防呆）。所有帳號、名稱都是僅為測試資料。"""
import pytest

from app import create_app
from app.extensions import db
from app.models import User


def _app():
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True, "WTF_CSRF_ENABLED": False})
    with app.app_context():
        db.create_all()
    return app


def _user(app, username, role, **extra):
    with app.app_context():
        user = User(username=username, display_name=f"測試{role}", role=role, **extra)
        user.set_password("pw")
        db.session.add(user)
        db.session.commit()
        return user.id


def _login(app, username, role):
    client = app.test_client()
    path = "/admin/login" if role == "admin" else "/login"
    client.post(path, data={"username": username, "password": "pw"})
    return client


# 第 12 項（S1-18）與第 4 項（實習履歷信箱）
@pytest.mark.parametrize("address, ok", [
    ("name@gmail.com", True), ("a.b+c_d%e-f@mail.school.edu.tw", True),
    ("<b>x</b>@e.test", False), ("abc", False), ("a@b", False), ("a b@c.com", False),
    ("x@e.t", False), ('"x"@e.test', False), ("x@-<i>.com", False),
])
def test_backup_email_rule(address, ok):
    from app.services import backup_email
    assert backup_email.is_valid_address(address) is ok


def test_internship_resume_email_uses_same_rule():
    from app.services import internship_resume_draft as drafts
    drafts.check_email({"email": ""})
    drafts.check_email({"email": "student@gmail.com"})
    for bad in ("abc", "<b>x</b>@e.test", "a" * 75 + "@gmail.com"):
        with pytest.raises(ValueError):
            drafts.check_email({"email": bad})
    with pytest.raises(ValueError, match="信箱"):
        drafts.check_dates({"email": "abc"})
