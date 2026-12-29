"""證照姓名比對（2026-12-17）：只在本機比、只提醒不擋、結果不含證照上的姓名。全部假資料，僅為測試資料。"""
import pytest

from app import create_app
from app.extensions import db
from app.models import AuditLog, CredentialRecord, DocumentExtraction, SourceDocument, User
from app.services import certificate_name_check
from app.services.certificate_name_check import compare_page


def word(text, left, top, right, bottom):
    return {"text": text, "bbox": [left, top, right, bottom], "confidence": 0.98}


def card(name):
    """技術士證：沒有「姓名」標籤，姓名在「丙級」正上方（位置照實際辨識結果）。"""
    words = [word("術士證", 738, 76, 1031, 216), word("電腦硬體裝修", 276, 660, 687, 749),
             word("級別", 1041, 763, 1164, 833), word("丙級", 1216, 771, 1357, 853),
             word("民國113年11月20日", 1038, 918, 1534, 991), word("勞動部發", 1338, 1005, 1575, 1054)]
    return words + ([word(name, 1176, 686, 1418, 777)] if name else [])


@pytest.mark.parametrize("printed, expected", [
    ("王小明", "match"), ("王小名", "similar"), ("王小", "similar"), ("劉大美", "mismatch"), (None, "unreadable"),
])
def test_technician_card_name_above_level(printed, expected):
    assert compare_page(card(printed), "王小明") == expected


def test_name_label_split_label_and_sentence_are_read():
    assert compare_page([word("姓名：劉大美", 0, 0, 200, 30)], "王小明") == "mismatch"
    assert compare_page([word("姓名", 0, 0, 60, 30), word("劉大美", 80, 0, 180, 30)], "王小明") == "mismatch"
    assert compare_page([word("茲證明劉大美同學參加研習", 0, 0, 400, 30)], "王小明") == "mismatch"
    assert compare_page([word("茲證明王小明同學參加研習", 0, 0, 400, 30)], "王小明") == "match"


def test_account_note_spaces_and_simplified_reading_still_match():
    assert compare_page([word("刘 小 美", 0, 0, 100, 30)], "劉小美（僅為測試資料）") == "match"


def test_hidden_name_and_english_certificate_are_unreadable_not_mismatch():
    assert compare_page([word("姓名：王○明", 0, 0, 200, 30)], "王小明") == "unreadable"
    assert compare_page([word("This certifies that Test Student", 0, 0, 400, 30)], "王小明") == "unreadable"


@pytest.fixture
def app(tmp_path):
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True,
                      "UPLOAD_FOLDER": str(tmp_path), "DOCUMENT_ANALYSIS_PROVIDER": "fake", "OCR_QUEUE_MODE": "manual"})
    with app.app_context():
        db.create_all()
        student = User(username="student_demo", display_name="王小明", role="student")
        student.set_password("pw")
        db.session.add(student)
        db.session.commit()
    return app


def add_document(app, pages, provider="rapidocr", document_type="credential"):
    with app.app_context():
        document = SourceDocument(owner_id=User.query.one().id, document_type=document_type, display_name="證照.png",
                                  file_path="missing.png", sha256="0" * 64, status="extracted")
        db.session.add(document)
        db.session.flush()
        db.session.add(DocumentExtraction(source_document_id=document.id, provider=provider, status="extracted", result_json={
            "courses": [], "credentials": [{"credential_name": "電腦硬體裝修"}], "draft_revision": "r1",
            "ocr_evidence": [{"page": index, "words": words} for index, words in enumerate(pages, 1)]}))
        db.session.commit()
        return document.id


def check(app, document_id):
    with app.app_context():
        document = db.session.get(SourceDocument, document_id)
        return certificate_name_check.check_document(document, document.owner)


def test_multi_page_warns_if_any_page_differs_and_mentions_unread_pages(app):
    assert check(app, add_document(app, [card("王小明"), card("劉大美")]))["status"] == "mismatch"
    both = check(app, add_document(app, [card("王小明"), card(None)]))
    assert both["status"] == "match" and "1 頁讀不到" in both["message"]


def test_manual_is_not_compared_and_transcript_is_skipped(app):
    assert check(app, add_document(app, [], provider="manual"))["status"] == "manual"
    assert check(app, add_document(app, [card("劉大美")], document_type="transcript")) is None


def test_mismatch_is_shown_but_student_can_still_confirm(app):
    document_id = add_document(app, [card("劉大美")])
    client = app.test_client()
    client.post("/login", data={"username": "student_demo", "password": "pw"})
    page = client.get(f"/student/learning-profile/documents/{document_id}/review").get_data(as_text=True)
    assert 'data-no-tip data-name-check="mismatch"' in page  # 沒有 data-no-tip 會被收進「?」看不到
    assert "劉大美" not in page.split('data-name-check="mismatch"')[1].split("</p>")[0]

    response = client.post(f"/student/learning-profile/documents/{document_id}/review/confirm", data={
        "draft_revision": "r1", "courses_json": "[]", "credential_name": "電腦硬體裝修丙級"})

    assert response.status_code == 302
    with app.app_context():
        assert CredentialRecord.query.count() == 1
        log = AuditLog.query.filter_by(action="learning_profile.document_confirm").one()
        assert log.detail_json["name_check"] == "mismatch" and "劉大美" not in str(log.detail_json)


def test_mismatch_waits_for_own_teacher_before_counting(app):
    """12-24 回報 F-136：姓名不一致的證照可以存，但導師看過原圖才算數；別班導師不能按。"""
    from app.models import ClassAdvisor, StudentProfile
    from app.services.graduation_check_service import certificate_status
    document_id = add_document(app, [card("劉大美")])
    with app.app_context():
        student = User.query.filter_by(username="student_demo").one()
        db.session.add(StudentProfile(user_id=student.id, student_no="TEST001", class_name="資管五甲", admission_year=111))
        for name, class_name in (("teacher_own", "資管五甲"), ("teacher_other", "資管五乙")):
            teacher = User(username=name, display_name="測試導師", role="teacher")
            teacher.set_password("pw")
            db.session.add(teacher)
            db.session.flush()
            db.session.add(ClassAdvisor(teacher_id=teacher.id, class_name=class_name, school_year=115))
        db.session.commit()
    student_client, own, other = app.test_client(), app.test_client(), app.test_client()
    for client, name in ((student_client, "student_demo"), (own, "teacher_own"), (other, "teacher_other")):
        client.post("/login", data={"username": name, "password": "pw"})
    student_client.post(f"/student/learning-profile/documents/{document_id}/review/confirm", data={
        "draft_revision": "r1", "courses_json": "[]", "credential_name": "電腦硬體裝修丙級"})

    def state():
        with app.app_context():
            student = User.query.filter_by(username="student_demo").one()
            return CredentialRecord.query.one().confirmation_status, len(certificate_status(student)["counted"])

    assert state() == ("awaiting_teacher", 0)
    assert "待導師確認" in student_client.get("/student/learning-profile/credentials").get_data(as_text=True)
    url = f"/teacher/documents/{document_id}/verify-name"
    assert student_client.post(url).status_code in (302, 403)
    assert other.post(url).status_code == 403
    assert state()[0] == "awaiting_teacher"
    assert "1 份證照或成績單的姓名、學號和帳號不一致" in own.get("/teacher/dashboard").get_data(as_text=True)
    assert own.post(url).status_code == 302
    assert state()[0] == "confirmed" and state()[1] == 1
    assert check(app, document_id)["status"] == "verified"
    with app.app_context():
        assert AuditLog.query.filter_by(action="learning_profile.name_verify").count() == 1


def test_waiting_document_stays_out_of_the_resume_and_button_follows_the_record(app):
    """待導師確認的文件不進履歷；帳號姓名後來改對，導師還是按得到。"""
    from app.models import CredentialRecord, SourceDocument, User
    from app.services import certificate_name_check, internship_resume
    from app.services.record_status import learning_profile_state
    with app.app_context():
        user = User.query.filter_by(role="student").first()
        document = SourceDocument(owner_id=user.id, document_type="credential", display_name="假證照.png",
                                  file_path="x/假證照.png", sha256="0" * 64, status="confirmed")
        db.session.add(document)
        db.session.flush()
        record = CredentialRecord(student_id=user.id, source_document_id=document.id, credential_name="假證照",
                                  confirmation_status=certificate_name_check.AWAITING)
        db.session.add(record)
        db.session.commit()
        assert learning_profile_state(document) == "pending-teacher"
        assert internship_resume.importable_documents(user) == []
        assert certificate_name_check.awaiting_count([user])[0] == 1
        document.status = "extracted"       # 學生又按重新辨識、還沒再確認
        db.session.commit()
        assert certificate_name_check.awaiting_count([user])[0] == 0
        document.status, record.confirmation_status = "confirmed", "confirmed"
        db.session.commit()
        assert learning_profile_state(document) == "confirmed"
        assert len(internship_resume.importable_documents(user)) == 1
