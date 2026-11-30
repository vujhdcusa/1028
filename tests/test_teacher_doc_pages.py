"""導師側欄「自傳與履歷」：學生自傳、實習履歷兩頁列出本班學生並連到全文（2026-11-29，僅為測試資料）。"""
from app.extensions import db
from app.models import User
from app.services import internship_resume_draft as drafts
from tests.test_autobiography import app, program  # noqa: F401
from tests.test_autobiography_suggestions import _context, setup  # noqa: F401


def _teacher(app):
    client = app.test_client()
    client.post("/staff/login", data={"username": "tea", "password": "pw"})
    return client


def test_sidebar_has_autobiography_and_resume_group(app, setup):
    html = _teacher(app).get("/teacher/targets").get_data(as_text=True)
    assert "自傳與履歷" in html
    assert "/teacher/autobiographies" in html and "/teacher/internship-resumes" in html


def test_autobiography_list_links_to_full_text_and_edit(app, setup):
    with app.test_request_context():
        student, _teacher_user, output = _context(app)
        sid, oid = student.id, output.id
    html = _teacher(app).get("/teacher/autobiographies").get_data(as_text=True)
    assert html.count("<h1") == 1
    assert "第 1 版" in html
    # 11-30 使用者：「看全文」跳到學生頁時自傳是收起來的，看不到；改成直接開組員做的完整備審頁
    assert f"/teacher/students/{sid}/autobiography/{oid}/portfolio" in html
    assert f"/teacher/students/{sid}/autobiography/{oid}/edit" in html
    assert _teacher(app).get(f"/teacher/students/{sid}/autobiography/{oid}/portfolio").status_code == 200


def test_resume_list_shows_saved_draft_link(app, setup):
    with app.test_request_context():
        student = User.query.filter_by(username="stu").one()
        student.student_profile.admission_year -= 3  # 推到專四以上，導師才看得到實習履歷
        db.session.commit()
        drafts.save(student, drafts.empty())
        db.session.commit()
        sid = student.id
    client = _teacher(app)
    html = client.get("/teacher/internship-resumes").get_data(as_text=True)
    assert f"/teacher/students/{sid}/internship-resume" in html
    assert client.get(f"/teacher/students/{sid}/internship-resume").status_code == 200


def test_student_cannot_open_teacher_lists(app, setup):
    assert setup.get("/teacher/autobiographies").status_code in (302, 403)
    assert setup.get("/teacher/internship-resumes").status_code in (302, 403)
