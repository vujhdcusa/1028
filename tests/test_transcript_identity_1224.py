"""成績單比對姓名學號、累計學分核對（2026-12-24 回報 F-279）。全部假資料，僅為測試資料。"""
import pytest

from app import create_app
from app.extensions import db
from app.models import ClassAdvisor, DocumentExtraction, LearningCourseRecord, SourceDocument, StudentProfile, User
from app.services import certificate_name_check as check
from app.services.ocr_pipeline import missing_credit_warning, printed_cumulative_credits
from app.services.pii_mask import mask_result


def word(text, left=0, top=0):
    return {"text": text, "bbox": [left, top, left + 100, top + 20], "confidence": 0.98}


def header(name, number):
    return [word(f"學號：{number}"), word(f"姓名：{name}", 300)]


@pytest.fixture
def app(tmp_path):
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True, "UPLOAD_FOLDER": str(tmp_path)})
    with app.app_context():
        db.create_all()
        for username, name, role in (("111000001", "王小明", "student"), ("fake-t", "測試導師", "teacher")):
            user = User(username=username, display_name=name, role=role)
            user.set_password("pw")
            db.session.add(user)
        db.session.flush()
        student, teacher = User.query.order_by(User.id).all()
        db.session.add(StudentProfile(user_id=student.id, student_no="111000001", class_name="資管五甲", admission_year=111))
        db.session.add(ClassAdvisor(teacher_id=teacher.id, class_name="資管五甲", school_year=115))
        db.session.commit()
    return app


@pytest.mark.parametrize("name, number, expected", [
    ("王小明", "111000001", "match"), ("劉大美", "111000099", "mismatch"), ("王小明", "111000099", "mismatch"),
    ("王小明", "111000007", "similar"), ("劉大美", "111000001", "similar"),
])
def test_name_and_number_compare(app, name, number, expected):
    with app.app_context():
        student = User.query.filter_by(role="student").one()
        assert check.compare_transcript(header(name, number), student) == expected


def test_only_the_result_is_kept_never_the_other_persons_identity(app):
    raw = {"document_type": "transcript", "courses": [], "identity_words": [header("劉大美", "111000099")]}
    with app.app_context():
        sealed = check.seal_identity(raw, User.query.filter_by(role="student").one())
    assert sealed["name_check"] == "mismatch"
    assert "劉大美" not in str(sealed) and "111000099" not in str(sealed)
    assert "identity_words" not in mask_result(raw)


def test_other_persons_transcript_waits_and_never_overwrites_own_grades(app):
    course = {"course_name": "管理學", "credits": 3, "score": 95, "semester": "上", "grade_level": "1年級"}
    with app.app_context():
        student = User.query.filter_by(role="student").one()
        db.session.add(LearningCourseRecord(student_id=student.id, course_name="管理學", normalized_course_name="管理學",
                                            credits=3, score=70, semester="上", grade_level="1年級", school_year=1,
                                            confirmation_status="confirmed"))
        document = SourceDocument(owner_id=student.id, document_type="transcript", display_name="成績單.png",
                                  file_path="missing.png", sha256="1" * 64, status="extracted")
        db.session.add(document)
        db.session.flush()
        db.session.add(DocumentExtraction(source_document_id=document.id, provider="rapidocr", status="extracted", result_json={
            "document_type": "transcript", "courses": [course], "credentials": [], "draft_revision": "r1", "name_check": "mismatch"}))
        db.session.commit()
        document_id = document.id
    client, teacher = app.test_client(), app.test_client()
    client.post("/login", data={"username": "111000001", "password": "pw"})
    teacher.post("/login", data={"username": "fake-t", "password": "pw"})
    page = client.get(f"/student/learning-profile/documents/{document_id}/review").get_data(as_text=True)
    assert 'data-name-check="mismatch"' in page and "別人的成績單" in page
    import json
    saved = client.post(f"/student/learning-profile/documents/{document_id}/review/confirm", data={
        "draft_revision": "r1", "courses_json": json.dumps([course], ensure_ascii=False), "credentials_json": "[]"})
    assert saved.status_code == 302, saved.get_data(as_text=True)[:500]

    def rows():
        with app.app_context():
            return sorted((c.score, c.confirmation_status) for c in LearningCourseRecord.query.all())

    assert rows() == [(70, "confirmed"), (95, "awaiting_teacher")]
    assert "1 份證照或成績單" in teacher.get("/teacher/dashboard").get_data(as_text=True)
    assert teacher.post(f"/teacher/documents/{document_id}/verify-name").status_code == 302
    assert rows() == [(95, "confirmed")]


def test_printed_cumulative_credits_reveal_missing_rows():
    printed = printed_cumulative_credits([word("累計學分", 0, 100), word("24.0", 200, 100), word("48.0", 320, 100),
                                          word("實得學分", 0, 140), word("99.0", 200, 140)])
    assert printed == 48
    courses = [{"credits": 3, "score": 80}, {"credits": 3, "score": 50}]
    assert "45 學分" in missing_credit_warning(printed, courses)
    assert missing_credit_warning(3, courses) is None and missing_credit_warning(None, courses) is None
