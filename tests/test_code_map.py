"""頁面與程式檔對照（2026-11-26 指導老師：口試可能要求現場改程式）。管理員頁面版使用者決定先不做。僅為測試資料。"""
import pytest

from app import create_app
from app.extensions import db
from app.models import User
from app.services import code_map


@pytest.fixture
def app():
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True, "WTF_CSRF_ENABLED": False})
    with app.app_context():
        db.create_all()
        for name, role in [("admin", "admin"), ("t1", "teacher"), ("stu", "student")]:
            user = User(username=name, display_name=name, role=role)
            user.set_password("pw-Test-1234")
            db.session.add(user)
        db.session.commit()
    return app


def test_map_finds_known_pages_with_files(app):
    rows = {row["url"]: row for row in code_map.pages(app)}
    resume = rows["/student/internship-resume"]
    assert resume["area"] == "學生" and resume["view"].startswith("app/routes/student.py:")
    assert "app/templates/student_internship_resume.html" in resume["templates"]
    assert "app/templates/student_portfolio_form.html" in rows["/student/portfolio/new"]["templates"]  # 透過輔助函式也找得到
    assert len(rows) > 80


def test_markdown_lists_every_area(app):
    text = code_map.to_markdown(app)
    for area in ("## 系統管理員", "## 班導師", "## 學生"):
        assert area in text

