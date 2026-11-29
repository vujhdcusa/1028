"""導師捷徑 /teacher/autobiography/review/<學號>：學生還沒有自傳時，依目標校系建草稿並導向審閱頁，不能 500。（僅為測試資料）

11-30 簡報截圖時發現：原本查 StudentTarget.user_id 與 target.admission_program，兩個都不存在。
"""
from app.extensions import db
from app.models import AdmissionProgram, StudentProfile, StudentTarget, User
from tests.test_autobiography import app, program  # noqa: F401
from tests.test_autobiography_suggestions import _context, setup  # noqa: F401


def test_shortcut_creates_draft_from_target_instead_of_500(app, setup):
    with app.test_request_context():
        student, _teacher, _output = _context(app)
        prog = AdmissionProgram.query.filter_by(program_code="208003").one()
        other = User(username="stu_shortcut", display_name="捷徑同學", role="student")
        other.set_password("pw")
        db.session.add(other)
        db.session.flush()
        db.session.add(StudentProfile(user_id=other.id, student_no="DEMO-0098",
                                      class_name=student.student_profile.class_name,
                                      admission_year=student.student_profile.admission_year))
        db.session.add(StudentTarget(student_id=other.id, rule_version_id=prog.id))
        db.session.commit()
    tea = app.test_client()
    tea.post("/staff/login", data={"username": "tea", "password": "pw"})
    res = tea.get("/teacher/autobiography/review/stu_shortcut")
    assert res.status_code == 302
    assert "/autobiography/program/" in res.headers["Location"]
    assert tea.get(res.headers["Location"]).status_code < 500
    assert tea.get("/teacher/autobiography/review/no_such_student").status_code == 404
