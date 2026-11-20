"""導師「建議修改」：導師選一句話提出替換，學生接受（存成新版）或不接受；原文不動、不能刪除紀錄。（僅為測試資料）"""
import pytest

from app.extensions import db
from app.models import AdmissionProgram, ClassAdvisor, Notification, User
from app.services import autobiography_service, autobiography_suggestion_service as sug
from tests.test_autobiography import ANSWERS, app, choose_target, login, program  # noqa: F401


@pytest.fixture()
def setup(app):
    client = login(app)
    choose_target(app, client)
    client.post("/student/autobiography/generate", data={"program_id": program(app), **ANSWERS})
    with app.test_request_context():
        student = User.query.filter_by(username="stu").one()
        teacher = User(username="tea", display_name="陳", role="teacher")
        teacher.set_password("pw")
        db.session.add(teacher)
        db.session.flush()
        db.session.add(ClassAdvisor(teacher_id=teacher.id, class_name=student.student_profile.class_name, school_year=115))
        db.session.commit()
    return client


def _context(app):
    student = User.query.filter_by(username="stu").one()
    teacher = User.query.filter_by(username="tea").one()
    prog = AdmissionProgram.query.filter_by(program_code="208003").one()
    return student, teacher, autobiography_service.latest_draft(student, prog)


def _quote(output):
    text = output.content_json["paragraphs"][0]["text"]
    return text, text[:8]


def test_teacher_suggestion_keeps_original_until_student_accepts(app, setup):
    with app.test_request_context():
        student, teacher, output = _context(app)
        text, quote = _quote(output)
        suggestion = sug.add(teacher, student, output, 0, 0, len(quote), "改過的開頭")
        assert suggestion.status == "pending" and suggestion.original == quote
        assert autobiography_service.latest_draft(student, output.program if hasattr(output, "program") else
                                                   AdmissionProgram.query.filter_by(program_code="208003").one()).id == output.id
        assert output.content_json["paragraphs"][0]["text"] == text  # 還沒接受，原文不動
        assert Notification.query.filter_by(recipient_id=student.id).filter(Notification.message.like("%建議修改%")).count() == 1


def test_accept_creates_new_version_with_replacement(app, setup):
    with app.test_request_context():
        student, teacher, output = _context(app)
        text, quote = _quote(output)
        suggestion = sug.add(teacher, student, output, 0, 0, len(quote), "改過的開頭")
        new_output = sug.accept(student, suggestion.id)
        assert new_output.id != output.id
        assert new_output.content_json["paragraphs"][0]["text"].startswith("改過的開頭")
        assert suggestion.status == "accepted" and suggestion.result_output_id == new_output.id
        assert output.content_json["paragraphs"][0]["text"] == text  # 舊版保留


def test_reject_marks_rejected_and_changes_nothing(app, setup):
    with app.test_request_context():
        student, teacher, output = _context(app)
        _text, quote = _quote(output)
        suggestion = sug.add(teacher, student, output, 0, 0, len(quote), "不要的修改")
        sug.reject(student, suggestion.id)
        assert suggestion.status == "rejected"
        prog = AdmissionProgram.query.filter_by(program_code="208003").one()
        assert autobiography_service.latest_draft(student, prog).id == output.id


def test_only_the_student_can_resolve_and_only_once(app, setup):
    with app.test_request_context():
        student, teacher, output = _context(app)
        _text, quote = _quote(output)
        suggestion = sug.add(teacher, student, output, 0, 0, len(quote), "改")
        with pytest.raises(sug.SuggestionError):
            sug.accept(teacher, suggestion.id)  # 導師不能替學生接受
        sug.reject(student, suggestion.id)
        with pytest.raises(sug.SuggestionError):
            sug.accept(student, suggestion.id)  # 已處理過


def test_stale_suggestion_when_original_text_is_gone(app, setup):
    with app.test_request_context():
        student, teacher, output = _context(app)
        text, quote = _quote(output)
        suggestion = sug.add(teacher, student, output, 0, 0, len(quote), "改")
        autobiography_service.save_edits(output, ["完全不同的內容"] + [p["text"] for p in output.content_json["paragraphs"][1:]], student)
        with pytest.raises(sug.SuggestionError, match="已經改過"):
            sug.accept(student, suggestion.id)
        assert suggestion.status == "stale"


def test_validation_rejects_bad_ranges_and_empty_replacement(app, setup):
    with app.test_request_context():
        student, teacher, output = _context(app)
        with pytest.raises(sug.SuggestionError):
            sug.add(teacher, student, output, 0, 5, 5, "x")  # 沒選到字
        with pytest.raises(sug.SuggestionError):
            sug.add(teacher, student, output, 99, 0, 3, "x")  # 沒有這一段
        with pytest.raises(sug.SuggestionError):
            sug.add(teacher, student, output, 0, 0, 3, "   ")  # 空白替換（要刪字請明確填「（刪除）」不支援）


def test_routes_teacher_adds_student_accepts(app, setup):
    client = setup
    with app.test_request_context():
        student, teacher, output = _context(app)
        sid, oid = student.id, output.id
        _text, quote = _quote(output)
    tea = app.test_client()
    tea.post("/staff/login", data={"username": "tea", "password": "pw"})
    response = tea.post(f"/teacher/students/{sid}/autobiography/{oid}/suggestions",
                        data={"paragraph": 0, "start": 0, "end": len(quote), "replacement": "老師改的"})
    assert response.status_code in (200, 302)
    with app.test_request_context():
        from app.models import AutobiographySuggestion
        suggestion = AutobiographySuggestion.query.one()
        suggestion_id = suggestion.id
    other = app.test_client()
    assert other.post(f"/student/autobiography/suggestions/{suggestion_id}/accept").status_code in (401, 403)
    accepted = client.post(f"/student/autobiography/suggestions/{suggestion_id}/accept")
    assert accepted.status_code in (200, 302)
    with app.test_request_context():
        assert AutobiographySuggestion.query.one().status == "accepted"
