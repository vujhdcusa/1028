"""導師自傳審閱頁：左側清單與上下一位只列有自傳的學生，且只有一個大標題。（僅為測試資料）"""
from app.extensions import db
from app.models import AdmissionProgram, PackageReview, StudentProfile, User
from app.services import autobiography_service
from tests.test_autobiography import app, program  # noqa: F401
from tests.test_autobiography_suggestions import _context, setup  # noqa: F401


def test_queue_skips_students_without_draft_and_has_one_heading(app, setup):
    with app.test_request_context():
        student, teacher, output = _context(app)
        prog = AdmissionProgram.query.filter_by(program_code="208003").one()
        other = User(username="stu_nodraft", display_name="沒自傳同學", role="student")
        other.set_password("pw")
        db.session.add(other)
        db.session.flush()
        db.session.add(StudentProfile(user_id=other.id, student_no="DEMO-0099",
                                      class_name=student.student_profile.class_name,
                                      admission_year=student.student_profile.admission_year))
        db.session.add(PackageReview(student_id=other.id, rule_version_id=prog.id, status="pending",
                                     snapshot_json={}))
        db.session.commit()
        sid, oid, other_id = student.id, output.id, other.id
    tea = app.test_client()
    tea.post("/staff/login", data={"username": "tea", "password": "pw"})
    html = tea.get(f"/teacher/students/{sid}/autobiography/{oid}/edit").get_data(as_text=True)
    assert f"/teacher/students/{other_id}/autobiography/program/" not in html
    assert html.count("<h1") == 1
