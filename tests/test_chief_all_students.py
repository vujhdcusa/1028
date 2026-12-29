"""科主任全年級學生檢視（唯讀）與轉學生由科主任、科辦處理（2026-11-19）。僅為測試資料。"""
from datetime import date

import pytest

from app import create_app
from app.extensions import db
from app.models import (AdmissionProgram, AuditLog, CredentialRecord, LearningCourseRecord, LearningProfileOutput,
                        SchoolAwardRecord, SourceDocument, StudentProfile, StudentTarget, TransferCreditRecord, User)
from app.models.attendance import AttendanceSummary
from app.services import autobiography_service
from app.services.journey_service import academic_year_of

SECRET_BIO = "這是祕密自傳全文XYZ"


@pytest.fixture
def app(tmp_path):
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True, "UPLOAD_FOLDER": str(tmp_path / "up")})
    with app.app_context():
        db.create_all()
        people = {}
        for name, role, title in [("chief", "staff", "主任"), ("vice", "staff", "副主任"), ("assist", "staff", "科助"),
                                  ("clerk", "staff", "其他行政人員"), ("t1", "teacher", None), ("s1", "student", None),
                                  ("s2", "student", None), ("s3", "student", None)]:
            user = User(username=name, display_name=name, role=role, job_title=title)
            user.set_password("pw")
            db.session.add(user)
            people[name] = user
        db.session.flush()
        year = academic_year_of(date.today())
        db.session.add_all([
            StudentProfile(user_id=people["s1"].id, student_no="S1", class_name="甲班", admission_year=year - 4),   # 專五
            StudentProfile(user_id=people["s2"].id, student_no="S2", class_name="乙班", admission_year=year),        # 專一
            StudentProfile(user_id=people["s3"].id, student_no="S3", class_name="甲班", admission_year=year - 2)])
        s1 = people["s1"]
        document = SourceDocument(owner_id=s1.id, document_type="credential", display_name="證.png", file_path="x",
                                  sha256="0" * 64, status="confirmed")
        db.session.add(document)
        db.session.flush()
        db.session.add_all([
            LearningCourseRecord(student_id=s1.id, school_year=1, semester="上", course_name="資料結構", normalized_course_name="資料結構",
                                 credits=3, score=88, confirmation_status="confirmed"),
            CredentialRecord(student_id=s1.id, credential_name="電腦軟體應用", level="丙級", confirmation_status="confirmed",
                             source_document_id=document.id),
            SchoolAwardRecord(student_id=s1.id, record_key="k1", record_type="reward", date="114/10/10", name="嘉獎", count=1,
                              reason="協助活動"),
            AttendanceSummary(student_id=s1.id, school_year=114, semester=1, totals={"曠課": 0, "病假": 4}),
        ])
        program = AdmissionProgram(program_code="D1", admission_year=115, school_name="測試大學", department_name="資管系", status="published")
        db.session.add(program)
        db.session.flush()
        db.session.add(StudentTarget(student_id=s1.id, rule_version_id=program.id))
        db.session.add(LearningProfileOutput(
            student_id=s1.id, output_type=autobiography_service.OUTPUT_TYPE, source_snapshot_json={},
            content_json={"program_id": program.id, "version": 1, "provider": "demo",
                          "paragraphs": [{"title": "段一", "text": SECRET_BIO}]}))
        db.session.commit()
        ids = {name: user.id for name, user in people.items()}
        ids["doc"] = document.id
    return app, ids


def _assistant_student_view_off(app_):
    """主任把科助的「查看全年級學生」關掉（2026-11-26 起預設開）。"""
    from app.models import SystemSetting
    with app_.app_context():
        db.session.add(SystemSetting(key="assistant_perm.student_view", value="0"))
        db.session.commit()


def login(app, name):
    client = app.test_client()
    path = "/staff/login" if name in ("chief", "vice", "assist", "clerk", "t1") else "/login"
    client.post(path, data={"username": name, "password": "pw"})
    return client


# ---------- 只有科主任看得到 ----------

def test_chief_vice_and_assistant_can_open_the_student_overview_and_detail(app):
    """2026-11-26 使用者決定：科助預設也能看；主任關掉「查看全年級學生」後科助看不到。"""
    app_, ids = app
    for name in ("chief", "vice", "assist"):
        client = login(app_, name)
        assert client.get("/staff/students").status_code == 200, name
        assert client.get(f"/staff/students/{ids['s1']}").status_code == 200, name
    _assistant_student_view_off(app_)
    for name in ("chief", "vice"):
        client = login(app_, name)
        assert client.get("/staff/students").status_code == 200
        assert client.get(f"/staff/students/{ids['s1']}").status_code == 200
    for name in ("assist", "clerk", "t1", "s1"):
        client = login(app_, name)
        assert client.get("/staff/students").status_code == 403, name
        assert client.get(f"/staff/students/{ids['s1']}").status_code == 403, name
    assert login(app_, "assist").get(f"/staff/documents/{ids['doc']}/view").status_code == 403
    assert app_.test_client().get("/staff/students").status_code in (401, 403)


def test_list_filters_by_grade_class_name_and_status(app):
    app_, ids = app
    client = login(app_, "chief")
    page = client.get("/staff/students").get_data(as_text=True)
    assert "S1" in page and "S2" in page and "S3" in page and "共 3 位" in page
    assert "S1" in client.get("/staff/students?grade=5").get_data(as_text=True)
    only_one = client.get("/staff/students?grade=1").get_data(as_text=True)
    assert "S2" in only_one and "S1" not in only_one.split("<tbody>")[1]
    by_class = client.get("/staff/students?class_name=甲班").get_data(as_text=True)
    assert "S3" in by_class and "S2" not in by_class.split("<tbody>")[1]
    assert "共 1 位" in client.get("/staff/students?q=S2").get_data(as_text=True)
    assert "共 0 位" in client.get("/staff/students?q=不存在").get_data(as_text=True)


def test_detail_shows_everything_read_only_and_logs_without_content(app):
    app_, ids = app
    client = login(app_, "chief")
    page = client.get(f"/staff/students/{ids['s1']}").get_data(as_text=True)
    for expected in ("畢業門檻", "資料結構", "電腦軟體應用", "協助活動", "病假 4", "測試大學", SECRET_BIO, "看原檔"):
        assert expected in page, expected
    assert "<form" not in page.split('id="grad"')[1].split("</section>")[0]
    with app_.app_context():
        logs = AuditLog.query.filter_by(action="staff.student_view").all()
        assert len(logs) == 1 and logs[0].user_id == ids["chief"] and logs[0].target_id == ids["s1"]
        assert SECRET_BIO not in str(logs[0].detail_json) and "資料結構" not in str(logs[0].detail_json)


def test_chief_can_open_confirmed_original_file_only(app):
    app_, ids = app
    client = login(app_, "chief")
    assert client.get("/staff/documents/9999/view").status_code == 404
    with app_.app_context():
        db.session.get(SourceDocument, ids["doc"]).status = "uploaded"
        db.session.commit()
    assert client.get(f"/staff/documents/{ids['doc']}/view").status_code == 404


# ---------- 轉學生 ----------

FORM = {"student_no": "T1130001", "display_name": "測試轉學生", "school_email": "t1130001@stu.ukn.edu.tw",
        "class_name": "甲班", "admission_year": "114"}


def test_staff_cannot_create_transfer_student(app):
    app_, _ = app
    for name in ("assist", "chief", "clerk", "t1", "s1"):
        assert login(app_, name).post("/staff/transfer-students", data=FORM).status_code == 403
    with app_.app_context():
        assert User.query.filter_by(username=FORM["student_no"]).count() == 0


def test_staff_confirms_existing_transfer_credit(app):
    app_, ids = app
    with app_.app_context():
        db.session.add(TransferCreditRecord(student_id=ids["s1"], status="submitted"))  # 12-02 走查第 33 項：尚未申請不能確認
        db.session.commit()
    assist = login(app_, "assist")
    assert assist.post(f"/staff/transfer-students/{ids['s1']}/confirm", data={"confirmed": "1"}).status_code == 302
    with app_.app_context():
        record = TransferCreditRecord.query.filter_by(student_id=ids["s1"]).one()
        assert record.teacher_confirmed and record.teacher_id == ids["assist"]
    assert login(app_, "t1").post(f"/teacher/students/{ids['s1']}/transfer-credit/confirm", data={"confirmed": "1"}).status_code == 403


def test_failed_and_retake_courses_and_punishments_for_assistant(app):
    """2026-11-26：科助也看得到不及格、需重修與懲處；之後同名科目及格就不算需重修。"""
    app_, ids = app
    with app_.app_context():
        for year, sem, name, score in [(1, "下", "會計學", 45), (2, "上", "會計學", 70), (2, "下", "統計學", 52)]:
            db.session.add(LearningCourseRecord(student_id=ids["s1"], school_year=year, semester=sem, course_name=name,
                                                normalized_course_name=name, credits=3, score=score,
                                                confirmation_status="confirmed"))
        db.session.add(SchoolAwardRecord(student_id=ids["s1"], record_key="k2", record_type="punishment", date="114/11/01",
                                         name="小過", count=1, reason="僅為測試資料"))
        db.session.commit()
    client = login(app_, "assist")
    listing = client.get("/staff/students").get_data(as_text=True)
    assert "2 科" in listing and "1 需重修" in listing and "1 筆" in listing
    detail = client.get(f"/staff/students/{ids['s1']}").get_data(as_text=True)
    section = detail.split('id="failed"')[1].split("</section>")[0]
    assert "統計學" in section and "需重修" in section and "已補修及格" in section
    assert "全年級學生" in client.get("/staff/dashboard").get_data(as_text=True)
    _assistant_student_view_off(app_)
    assert "/staff/students" not in login(app_, "assist").get("/staff/dashboard").get_data(as_text=True)
