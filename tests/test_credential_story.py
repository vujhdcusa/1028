"""證照、經歷上傳時就能寫自傳材料（12-14）。僅為測試資料。"""
import io
from types import SimpleNamespace

from app import db
from app.models import CredentialRecord, DocumentExtraction, User
from app.services.autobiography_service import build_facts
from tests.test_cloud_storage_routes import login, make_app

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 64
FORM = {"document_type": "credential", "credential_upload_mode": "manual", "credential_category": "語言檢定",
        "credential_name": "範例英文檢定", "credential_issuing_organization": "範例單位",
        "credential_challenge": "聽力太快", "credential_learned": "每天聽十分鐘"}


def _upload(client, **extra):
    return client.post("/student/learning-profile/documents", content_type="multipart/form-data",
                       data={**FORM, **extra, "file": (io.BytesIO(PNG), "a.png")})


def test_new_experience_shows_details_without_clicking(tmp_path):
    html = login(make_app(tmp_path)).get("/student/portfolio/new?category=activity").get_data(as_text=True)
    tag = html.split("寫自傳用的細節", 1)[0].rsplit("<details", 1)[1].split(">", 1)[0]
    assert " open" in tag


def test_credential_story_is_saved_and_used_for_autobiography(tmp_path):
    app = make_app(tmp_path)
    client = login(app)
    page = client.get("/student/learning-profile/upload?type=credential&mode=manual").get_data(as_text=True)
    assert 'name="credential_challenge"' in page and 'name="credential_learned"' in page
    assert _upload(client).status_code == 302
    with app.app_context():
        record = CredentialRecord.query.one()
        assert (record.challenge, record.learned) == ("聽力太快", "每天聽十分鐘")
        facts = build_facts(db.session.get(User, record.student_id), SimpleNamespace(items=[], highlights=[], required_documents=None))
        assert "準備時最難的地方：聽力太快" in facts["items"][0]["text"]
        doc_id = record.source_document_id
        # 模擬重新辨識：結果裡沒有學生寫的字
        extraction = DocumentExtraction.query.one()
        extraction.result_json = {"courses": [], "credentials": [{"credential_name": "範例英文檢定"}]}
        db.session.commit()
    page = client.get(f"/student/learning-profile/documents/{doc_id}/review").get_data(as_text=True)
    assert "聽力太快" in page
    assert "每天聽十分鐘" in client.get("/student/learning-profile/credentials").get_data(as_text=True)


def test_story_can_be_cleared_and_has_a_limit(tmp_path):
    app = make_app(tmp_path)
    client = login(app)
    _upload(client)
    with app.app_context():
        doc_id = CredentialRecord.query.one().source_document_id
        revision = DocumentExtraction.query.one().result_json["draft_revision"]
    url = f"/student/learning-profile/documents/{doc_id}/review/confirm"
    data = {**FORM, "courses_json": "[]", "draft_revision": revision}
    assert client.post(url, data={**data, "credential_learned": "字" * 501}).status_code == 400
    assert client.post(url, data={**data, "credential_challenge": "", "credential_learned": ""}).status_code == 302
    with app.app_context():
        assert CredentialRecord.query.one().challenge is None
