"""12-28 大測試修正（B4 組）：S-01 連結型佐證、S-02 控制字元、S-06 手動登錄失敗不留草稿、S-07 重複上傳、A-10 AI 總覽狀態字。

僅為測試資料（合成帳號、合成圖片）。
"""
import io
from datetime import date, timedelta
from pathlib import Path

from app import create_app
from app.extensions import db
from app.models import CredentialRecord, Portfolio, PortfolioEvidence, SourceDocument, User
from tests.test_cloud_storage_routes import login, make_app, png_bytes

UPLOAD = "/student/learning-profile/documents"


def manual_form(**changes):
    form = {"document_type": "credential", "credential_upload_mode": "manual", "credential_category": "語言檢定",
            "credential_name": "僅為測試資料檢定", "credential_issuing_organization": "僅為測試資料單位",
            "credential_level": "785 分", "credential_issue_date": "2025-05-01",
            "file": (io.BytesIO(png_bytes()), "ok.png")}
    form.update(changes)
    return form


def post_manual(client, **changes):
    return client.post(UPLOAD, data=manual_form(**changes), content_type="multipart/form-data")


def stored_files(tmp_path):
    return [path for path in Path(tmp_path / "uploads").rglob("*") if path.is_file()]


# ---------- S-01 ----------

def test_link_evidence_download_and_view_return_404_not_500(tmp_path):
    app = make_app(tmp_path)
    with app.app_context():
        student = User.query.filter_by(username="student_syn").one()
        record = Portfolio(student_id=student.id, title="僅為測試資料", category="activity", status="draft")
        db.session.add(record)
        db.session.flush()
        link = PortfolioEvidence(portfolio_id=record.id, evidence_type="link", display_name="僅為測試資料連結",
                                 external_url="https://example.com/demo")
        db.session.add(link)
        db.session.commit()
        evidence_id = link.id
    client = login(app)
    for path in (f"/student/evidence/{evidence_id}", f"/student/evidence/{evidence_id}/view"):
        response = client.get(path)
        assert response.status_code == 404, path
        assert "Location" not in response.headers


# ---------- S-02 ----------

def test_control_characters_are_removed_on_save_and_do_not_break_word_export(tmp_path):
    from tests.test_journey_docx import make_app as journey_app
    app = journey_app()
    client = app.test_client()
    client.post("/login", data={"username": "stu", "password": "pw"})
    response = client.post("/student/portfolio", data={
        "title": "\x00僅為測試\x07資料\x00", "category": "activity", "description": "第一行\n第二行\x0b\x1f", "role": "組\x00長"})
    assert response.status_code in (302, 303), response.get_data(as_text=True)[:300]
    with app.app_context():
        saved = Portfolio.query.filter_by(category="activity").one()
        assert saved.title == "僅為測試資料" and saved.description == "第一行\n第二行" and saved.role == "組長"
        # 修正前就存進去的舊資料：匯出時也要清掉，不能整份失敗
        student = User.query.filter_by(username="stu").one()
        db.session.add(Portfolio(student_id=student.id, title="舊\x00資料", category="service", status="draft",
                                 description="內\x01容", learned="學\x00到"))
        db.session.add(CredentialRecord(student_id=student.id, credential_name="舊\x00證照", confirmation_status="confirmed"))
        db.session.commit()
    exported = client.get("/student/journey.docx")
    assert exported.status_code == 200
    from docx import Document
    text = "\n".join(paragraph.text for paragraph in Document(io.BytesIO(exported.data)).paragraphs)
    assert "舊資料" in text and "內容：內容" in text and "舊證照" in text and "\x00" not in text


# ---------- S-06 ----------

def test_manual_credential_rejected_before_saving_and_stays_on_form(tmp_path):
    app = make_app(tmp_path)
    client = login(app)
    tomorrow = (date.today() + timedelta(days=1)).isoformat()
    cases = (({"credential_issue_date": "2999-12-31"}, "取得日期不能是未來的日期"),
             ({"credential_issue_date": tomorrow}, "取得日期不能是未來的日期"),
             ({"credential_issue_date": "1900-01-01"}, "取得日期太早了"),
             ({"credential_issue_date": "不是日期"}, "取得日期須為有效的西元日期"),
             ({"credential_name": "長" * 201}, "超過字數限制"))
    for changes, message in cases:
        response = post_manual(client, **changes)
        html = response.get_data(as_text=True)
        assert response.status_code == 400 and message in html, changes
        assert "製發日期" not in html and "資料尚未儲存" not in html
        assert 'name="credential_issuing_organization"' in html and "僅為測試資料單位" in html  # 留在原表單、填過的還在
    with app.app_context():
        assert SourceDocument.query.count() == 0 and CredentialRecord.query.count() == 0
    assert stored_files(tmp_path) == []


def test_manual_credential_rejected_after_saving_is_withdrawn(tmp_path, monkeypatch):
    """存檔前的檢查沒攔到、到確認那一步才被擋時（這裡故意關掉前面的檢查），剛存的檔和草稿要撤掉。"""
    from app.models import AuditLog
    from app.routes import student as student_routes
    app = make_app(tmp_path)
    client = login(app)
    monkeypatch.setattr(student_routes, "_check_manual_credential_form", lambda user: None)
    response = post_manual(client, credential_issue_date="2999-12-31")
    html = response.get_data(as_text=True)
    assert response.status_code == 400 and "取得日期不能是未來的日期" in html and "資料尚未儲存" not in html
    with app.app_context():
        assert SourceDocument.query.count() == 0 and CredentialRecord.query.count() == 0
        assert AuditLog.query.filter_by(action="document.delete").count() == 1  # 刪除留操作紀錄
    assert stored_files(tmp_path) == []
    monkeypatch.undo()
    ok = post_manual(client)
    assert ok.status_code == 302
    with app.app_context():
        assert CredentialRecord.query.count() == 1 and SourceDocument.query.one().status == "confirmed"


# ---------- S-07 ----------

def test_same_manual_credential_is_not_recorded_twice(tmp_path):
    app = make_app(tmp_path)
    client = login(app)
    assert post_manual(client).status_code == 302
    again = post_manual(client)
    assert again.status_code == 400 and "這張證照已經登錄過了" in again.get_data(as_text=True)
    # 同一張圖、不同日期（例如重考）是另一張證照，可以登錄
    assert post_manual(client, credential_issue_date="2025-11-01").status_code == 302
    with app.app_context():
        assert CredentialRecord.query.count() == 2 and SourceDocument.query.count() == 2


def test_same_file_waiting_is_not_accepted_again(tmp_path, monkeypatch):
    from app.services import ocr_queue
    app = make_app(tmp_path)
    client = login(app)
    monkeypatch.setattr(ocr_queue, "enqueue", lambda *args, **kwargs: None)  # 停在排隊辨識
    def send():
        return client.post(UPLOAD, data={"document_type": "transcript", "file": (io.BytesIO(png_bytes()), "transcript.png")},
                           content_type="multipart/form-data")
    assert send().status_code == 302
    for _ in range(3):
        again = send()
        assert again.status_code == 400 and "這份檔案已經上傳過了" in again.get_data(as_text=True)
    batch = client.post(UPLOAD, data={"document_type": "credential", "credential_upload_mode": "ocr",
                                      "file": [(io.BytesIO(png_bytes()), "a.png"), (io.BytesIO(png_bytes()), "b.png")]},
                        content_type="multipart/form-data")
    assert batch.status_code == 302  # 證照和成績單分開算
    blocked = client.post(UPLOAD, data={"document_type": "credential", "credential_upload_mode": "ocr",
                                        "file": [(io.BytesIO(png_bytes()), "c.png"), (io.BytesIO(png_bytes()), "d.png")]},
                          content_type="multipart/form-data")
    assert blocked.status_code == 400 and "已經上傳過了" in blocked.get_data(as_text=True)
    other = login(app, "other_syn").post(UPLOAD, data={"document_type": "transcript", "file": (io.BytesIO(png_bytes()), "t.png")},
                                        content_type="multipart/form-data")
    assert other.status_code == 302  # 別的學生傳同一份不受影響
    with app.app_context():
        mine = User.query.filter_by(username="student_syn").one().id
        assert SourceDocument.query.filter_by(owner_id=mine, document_type="transcript").count() == 1
        # 辨識失敗或已確認的可以重傳（示範時重傳同一張成績單）
        for status in ("analysis_failed", "confirmed"):
            SourceDocument.query.filter_by(owner_id=mine, document_type="transcript").update({"status": status})
            db.session.commit()
            assert send().status_code == 302
            SourceDocument.query.filter_by(owner_id=mine, document_type="transcript", status="queued").delete()
            db.session.commit()


# ---------- A-10 ----------

def _admin_app(tmp_path, **config):
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True, "WTF_CSRF_ENABLED": False,
                      "TWO_FACTOR_REQUIRED": False, "ADMIN_TWO_FACTOR_REQUIRED": False,
                      "UPLOAD_FOLDER": str(tmp_path), **config})
    with app.app_context():
        db.create_all()
        admin = User(username="adm", display_name="合成管理員", role="admin")
        admin.set_password("pw")
        db.session.add(admin)
        db.session.commit()
    client = app.test_client()
    client.post("/login", data={"username": "adm", "password": "pw"})
    return client


def test_ai_overview_without_ai_does_not_say_on(tmp_path):
    html = _admin_app(tmp_path, AI_ENABLED=False).get("/admin/ai-overview").get_data(as_text=True)
    assert "目前沒有啟用任何 AI" in html
    assert "：開啟中</p>" not in html and "開關開著，但目前沒有啟用 AI，改走固定流程" in html
    assert "沒有啟用任何 AI 時，改走不用 AI 的固定流程" not in html  # 各塊不再重複頁首那句
    assert "不受功能開關控制。" in html


def test_ai_overview_with_ai_still_says_on(tmp_path):
    html = _admin_app(tmp_path, AI_ENABLED=True, AI_PROVIDER="ollama").get("/admin/ai-overview").get_data(as_text=True)
    assert "目前沒有啟用任何 AI" not in html
    assert "：開啟中</p>" in html and "開關開著，但目前沒有啟用 AI" not in html
