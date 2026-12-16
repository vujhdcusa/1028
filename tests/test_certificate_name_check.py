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
        "draft_revision": "r1", "courses_json": "[]", "credential_name": "電腦硬體裝修"})

    assert response.status_code == 302
    with app.app_context():
        assert CredentialRecord.query.count() == 1
        log = AuditLog.query.filter_by(action="learning_profile.document_confirm").one()
        assert log.detail_json["name_check"] == "mismatch" and "劉大美" not in str(log.detail_json)
