"""學生上傳自己改好的實習履歷（2026-12-01）。全部是假資料，僅為測試資料。"""
from datetime import date
from io import BytesIO

from app import create_app
from app.extensions import db
from app.models import AuditLog, ClassAdvisor, LearningProfileOutput, StudentProfile, User
from app.services import internship_uploads
from app.services.journey_service import academic_year_of
from app.services.teacher_scope import effective_school_year

FAKE_PDF = b"%PDF-1.4\n% fake test file\n"
FAKE_DOCX = b"PK\x03\x04fake-test-docx"


def _make_app(tmp_path, grade=4):
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True, "UPLOAD_FOLDER": str(tmp_path)})
    with app.app_context():
        db.create_all()
        users = {}
        for name, role in (("fake-stu", "student"), ("fake-other", "student"), ("fake-t", "teacher")):
            user = User(username=name, display_name=name, role=role)
            user.set_password("fake-pw")
            db.session.add(user)
            users[name] = user
        db.session.flush()
        for name in ("fake-stu", "fake-other"):
            db.session.add(StudentProfile(user_id=users[name].id, student_no=name, class_name="假班",
                                          admission_year=academic_year_of(date.today()) - (grade - 1)))
            db.session.add(AuditLog(user_id=users[name].id, action="student.welcome_done"))
        db.session.add(ClassAdvisor(teacher_id=users["fake-t"].id, class_name="假班", school_year=effective_school_year()))
        db.session.commit()
    return app


def _client(app, username):
    client = app.test_client()
    with app.app_context():
        user_id = User.query.filter_by(username=username).one().id
    with client.session_transaction() as session:
        session["user_id"] = user_id
    return client


def _post(client, data, name):
    return client.post("/student/internship-resume/upload", data={"resume_file": (BytesIO(data), name)},
                       content_type="multipart/form-data")


def test_student_uploads_versions_and_teacher_downloads(tmp_path):
    app = _make_app(tmp_path)
    student = _client(app, "fake-stu")
    assert "上傳我改好的履歷" in student.get("/student/internship-resume").get_data(as_text=True)
    assert "upload=ok" in _post(student, FAKE_PDF, "我的履歷.pdf").headers["Location"]
    assert "upload=ok" in _post(student, FAKE_DOCX, "我的履歷v2.docx").headers["Location"]
    page = student.get("/student/internship-resume").get_data(as_text=True)
    assert "我的履歷.pdf" in page and "我的履歷v2.docx" in page
    with app.app_context():
        rows = LearningProfileOutput.query.filter_by(output_type=internship_uploads.OUTPUT_TYPE).order_by(LearningProfileOutput.id).all()
        assert len(rows) == 2                       # 每次另存，不覆蓋
        first_id, student_id = rows[0].id, rows[0].student_id
    download = student.get(f"/student/internship-resume/uploads/{first_id}")
    assert download.status_code == 200 and download.data == FAKE_PDF
    assert _client(app, "fake-other").get(f"/student/internship-resume/uploads/{first_id}").status_code == 404
    teacher = _client(app, "fake-t")
    view = teacher.get(f"/teacher/students/{student_id}/internship-resume").get_data(as_text=True)
    assert "學生上傳的版本（2 份）" in view
    assert teacher.get(f"/teacher/students/{student_id}/internship-resume/uploads/{first_id}").data == FAKE_PDF


def test_upload_rejects_wrong_files_and_preview_students(tmp_path):
    app = _make_app(tmp_path)
    student = _client(app, "fake-stu")
    assert "upload=fail" in _post(student, b"just text", "履歷.txt").headers["Location"]
    assert "upload=fail" in _post(student, b"not really a pdf", "假.pdf").headers["Location"]   # 只看副檔名不算
    young = _make_app(tmp_path / "g3", grade=3)
    assert "upload=closed" in _post(_client(young, "fake-stu"), FAKE_PDF, "a.pdf").headers["Location"]
    with app.app_context():
        assert LearningProfileOutput.query.filter_by(output_type=internship_uploads.OUTPUT_TYPE).count() == 0
