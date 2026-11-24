"""導師授權及 AI 外送規則。所有身分與資料皆為合成樣本，僅供測試。"""

from datetime import date
from io import BytesIO
import json

import openpyxl
import pytest

from app import create_app
from app.extensions import db
from app.models import (
    AdmissionProgram, AttendanceSummary, ClassAdvisor, CredentialRecord, LearningProfileOutput,
    SourceDocument, StudentProfile, User,
)
from app.services import assistant_service, assistant_tools, autobiography_service, gemini_client
from app.services.admission_service import import_seed_programs
from app.services.journey_service import academic_year_of
from app.services.teacher_scope import advised_classes, advisors_for_student, can_view_student, students_for_teacher

STUDENT_NAME = "測試姓名甲"
OTHER_NAME = "測試同學乙"
STUDENT_NO = "TEST-S501"
OTHER_NO = "TEST-S502"
PHONE = "02-2345-6789"
ADDRESS = "臺北市中正區測試路二段123號5樓"
ABSENCE = "心理假合計 47 節"
CLASS_NAME = "測試甲班"
YEAR = academic_year_of(date.today())


@pytest.fixture
def demo(tmp_path):
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True,
                      "UPLOAD_FOLDER": str(tmp_path)})
    with app.app_context():
        db.create_all()
        import_seed_programs()
        student = User(username="fake-s1", display_name=STUDENT_NAME, role="student")
        other = User(username="fake-s2", display_name=OTHER_NAME, role="student")
        former = User(username="fake-t1", display_name="測試導師甲", role="teacher")
        successor = User(username="fake-t2", display_name="測試導師乙", role="teacher")
        for user in (student, other, former, successor):
            user.set_password("fake-test-password")
        db.session.add_all([student, other, former, successor])
        db.session.flush()
        path = tmp_path / "test-only.pdf"
        path.write_bytes(b"%PDF-1.4 test-only")
        assignment = ClassAdvisor(teacher_id=former.id, class_name=CLASS_NAME, school_year=YEAR)
        document = SourceDocument(owner_id=student.id, document_type="transcript", display_name=path.name,
                                  file_path=str(path), status="confirmed", sha256="0" * 64)
        db.session.add_all([
            StudentProfile(user_id=student.id, student_no=STUDENT_NO, class_name=CLASS_NAME,
                           admission_year=YEAR - 2),
            StudentProfile(user_id=other.id, student_no=OTHER_NO, class_name="測試乙班",
                           admission_year=YEAR - 2),
            AttendanceSummary(student_id=student.id, school_year=YEAR - 1, semester=2, totals={"曠課": 47}),
            assignment, document,
        ])
        db.session.commit()
        ids = student.id, former.id, successor.id, assignment.id, document.id
    return app, ids


def session_client(app, user_id):
    client = app.test_client()
    with client.session_transaction() as session:
        session["user_id"] = user_id
    return client


def assert_scope(app, teacher_id, student_id, document_id, allowed):
    client = session_client(app, teacher_id)
    expected_status = 200 if allowed else 403
    for path in (f"/teacher/students/{student_id}", f"/teacher/documents/{document_id}/view",
                 f"/teacher/students/{student_id}/attendance-records"):
        assert client.get(path).status_code == expected_status
    report = client.get("/teacher/class-overview.xlsx")
    assert report.status_code == 200
    workbook = openpyxl.load_workbook(BytesIO(report.data), read_only=True)
    try:
        rows = list(workbook["班級總覽"].values)
        assert any(STUDENT_NO in row for row in rows) is allowed
    finally:
        workbook.close()
    with app.app_context():
        teacher = db.session.get(User, teacher_id)
        assert bool(assistant_tools.list_my_class_students(teacher)["students"]) is allowed
        assert can_view_student(teacher, db.session.get(User, student_id)) is allowed


@pytest.mark.parametrize("reassigned", [False, True], ids=["retired", "same-class-reassigned"])
def test_advisor_scope_shared_after_school_year_changes(demo, reassigned):
    app, (student, former, successor, assignment, document) = demo
    assert_scope(app, former, student, document, allowed=True)

    with app.app_context():
        db.session.get(ClassAdvisor, assignment).school_year = YEAR - 1
        db.session.add(ClassAdvisor(teacher_id=former, class_name=CLASS_NAME, school_year=YEAR + 1))
        if reassigned:
            db.session.add(ClassAdvisor(teacher_id=successor, class_name=CLASS_NAME, school_year=YEAR))
        db.session.commit()
        former_advisor = db.session.get(User, former)
        assert advised_classes(former_advisor) == []
        assert students_for_teacher(former_advisor) == []
        assert [teacher.id for teacher in advisors_for_student(db.session.get(User, student))] == (
            [successor] if reassigned else []
        )

    assert_scope(app, former, student, document, allowed=False)
    assert_scope(app, successor, student, document, allowed=reassigned)


def capture_requests(monkeypatch, *replies):
    seen = []
    post = gemini_client._post

    def opener(request, timeout):
        seen.append(json.loads(request.data))
        return BytesIO(json.dumps({"candidates": [{"content": replies[len(seen) - 1]}]}).encode())

    def with_fake_opener(body, api_key, _opener, model=None):
        return post(body, "fake-test-key", opener, model=model)

    monkeypatch.setattr(gemini_client, "_post", with_fake_opener)
    return seen


def assert_private(values):
    payload = json.dumps(values, ensure_ascii=False)
    for secret in (STUDENT_NAME, OTHER_NAME, STUDENT_NO, OTHER_NO, PHONE, ADDRESS,
                   ABSENCE, "47 節", "缺曠", "未建檔測試人", "+886 912-345-678"):
        assert secret not in payload


def test_assistant_outbound_chat_uses_temporary_student_reference(demo, monkeypatch):
    app, (student_id, teacher_id, _, _, _) = demo
    seen = capture_requests(
        monkeypatch,
        {"role": "model", "parts": [{"functionCall": {"name": "list_my_class_students", "args": {}}}]},
        {"role": "model", "parts": [{"functionCall": {"name": "get_student_overview",
                                                       "args": {"student_ref": "學生代號1"}}}]},
        {"role": "model", "parts": [{"text": "學生代號1 查詢完成"}]},
    )
    with app.app_context():
        subject = db.session.get(User, student_id)
        db.session.add(CredentialRecord(student_id=student_id,
                                        credential_name=f"測試證照 {subject.display_name} {PHONE} {ADDRESS}",
                                        confirmation_status="confirmed"))
        db.session.commit()
        teacher = db.session.get(User, teacher_id)
        result = assistant_service.ask(
            teacher, f"查姓名：{STUDENT_NAME}（{STUDENT_NO}）的證照，另一位是{OTHER_NAME}",
            history=[{"role": "user", "text": f"{OTHER_NO}，姓名：未建檔測試人。"},
                     {"role": "assistant", "text": ABSENCE},
                     {"role": "user", "text": "另一支電話是 +886 912-345-678"}],
            page=f"測試頁 {PHONE} {ADDRESS}",
        )
        assert_private(assistant_tools.get_my_overview(subject))

    assert result["steps"] == ["查本班學生", "查學生資料"]
    assert result["answer"] == f"{STUDENT_NAME} 查詢完成"
    assert len(seen) == 3
    assert_private(seen)
    assert "學生代號1" in json.dumps(seen[0]["contents"][-1], ensure_ascii=False)
    overview = seen[2]["contents"][-1]["parts"][0]["functionResponse"]["response"]["result"]
    assert overview["current_grade"] == "專三"
    assert "測試證照" in overview["credentials"][0]
    assert not {"name", "student_no", "class_name", "phone", "address", "attendance"} & overview.keys()


def test_autobiography_outbound_prompt_masks_answers_and_evidence(demo, monkeypatch):
    app, (student_id, _, _, _, _) = demo
    seen = capture_requests(monkeypatch, {"parts": [{"text": json.dumps({
        "paragraphs": [{"title": "測試段落", "text": "我參加專題", "sources": []}],
    })}]})
    monkeypatch.setattr(autobiography_service, "ollama_ready", lambda: False)
    answer = f"我是{STUDENT_NAME}（{STUDENT_NO}），電話 {PHONE}，住在{ADDRESS}，我參加專題。"
    with app.app_context():
        student = db.session.get(User, student_id)
        program = AdmissionProgram.query.filter_by(program_code="208003").one()
        db.session.add(CredentialRecord(student_id=student_id, credential_name=f"證照 {OTHER_NAME} {OTHER_NO}",
                                        confirmation_status="confirmed"))
        db.session.commit()
        output = autobiography_service.generate_draft(
            student, program, {"motivation": answer, "proud": ABSENCE}, api_key="fake-test-key",
        )
        assert output.content_json["answers"]["motivation"] == answer

    assert len(seen) == 1
    assert_private(seen)
    assert "我參加專題" in seen[0]["contents"][0]["parts"][0]["text"]


def test_assistant_consistency_masks_saved_autobiography(demo, monkeypatch):
    app, (student_id, _, _, _, _) = demo
    seen = capture_requests(
        monkeypatch,
        {"role": "model", "parts": [{"functionCall": {"name": "check_my_autobiography",
                                                       "args": {"program_code": "208003"}}}]},
        {"role": "model", "parts": [{"text": "查詢完成"}]},
    )
    with app.app_context():
        program = AdmissionProgram.query.filter_by(program_code="208003").one()
        db.session.add(LearningProfileOutput(
            student_id=student_id, output_type=autobiography_service.OUTPUT_TYPE, source_snapshot_json={},
            content_json={"program_id": program.id, "paragraphs": [
                {"title": STUDENT_NAME, "text": f"{STUDENT_NO}，電話 {PHONE}，住在{ADDRESS}，我參加專題。"},
                {"title": "另一段", "text": ABSENCE},
            ]},
        ))
        db.session.commit()
        assistant_service.ask(db.session.get(User, student_id), "檢查我的自傳")

    assert len(seen) == 2
    assert_private(seen)
    assert "我參加專題" in json.dumps(seen[1]["contents"][-1], ensure_ascii=False)



def test_rewrite_and_resume_use_the_same_outbound_privacy_rules(demo, monkeypatch):
    from app.services import ai_gateway, autobiography_assistant_service, internship_resume_draft

    app, (student_id, _, _, _, _) = demo
    seen = []

    def fake_gateway(prompt, schema, **kwargs):
        seen.append(prompt)
        return {"text": "我在家庭生活中學會了負責。"}, "fake"

    monkeypatch.setattr(ai_gateway, "generate_json", fake_gateway)
    with app.app_context():
        student = db.session.get(User, student_id)
        raw = f"{STUDENT_NAME}與{OTHER_NAME}分享作品，學號：{STUDENT_NO}，電話 {PHONE}，住在{ADDRESS}。"
        outbound = autobiography_assistant_service.redact_personal_info(raw, student)
        autobiography_assistant_service.generate_rewrite(outbound)
        internship_resume_draft.family_paragraph(student, f"我家三個人，{raw}")
        internship_resume_draft.family_paragraph(student, f"我家三個人，{ABSENCE}。")

    assert len(seen) == 3
    assert_private(seen)
    assert "分享作品" in seen[0] and "我家三個人" in seen[1]
