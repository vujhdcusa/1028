"""AI 整理實習與學習檔案。資料僅為測試資料；AI 一律換成假的。"""
import io
from types import SimpleNamespace

import pytest
from pptx import Presentation

from app.extensions import db
from app.models import AuditLog, Portfolio, PortfolioEvidence, User
from app.services import ai_gateway, record_summary
from app.services.gemini_client import AIUnavailable
from tests.test_cloud_storage_routes import login, make_app

DRAFT = {"summary": "假AI摘要內容", "highlights": "假AI重點", "learned": "假AI學到的事"}


def pptx_bytes(text):
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[1])
    slide.shapes.title.text = "僅為測試資料"
    slide.placeholders[1].text = text
    buffer = io.BytesIO()
    prs.save(buffer)
    return buffer.getvalue()


def setup(tmp_path, category="internship", text="僅為測試資料 實習成果"):
    app = make_app(tmp_path)
    client = login(app)
    with app.app_context():
        student = User.query.filter_by(username="student_syn").one()
        portfolio = Portfolio(student_id=student.id, title="合成實習", category=category,
                              description="原本的說明")
        db.session.add(portfolio)
        db.session.commit()
        pid = portfolio.id
    if category == "award":
        return app, client, pid, None
    client.post(f"/student/portfolio/{pid}/evidence",
                data={"file": (io.BytesIO(pptx_bytes(text)), "report.pptx")},
                content_type="multipart/form-data")
    with app.app_context():
        eid = PortfolioEvidence.query.filter_by(portfolio_id=pid).one().id
    return app, client, pid, eid


@pytest.fixture
def fake_ai(monkeypatch):
    seen = []

    def fake(prompt, schema, known=()):
        seen.append(prompt)
        return dict(DRAFT), "fake"
    monkeypatch.setattr(ai_gateway, "generate_json", fake)
    return seen


def test_pptx_text_extracted(tmp_path):
    app, _, _, eid = setup(tmp_path)
    with app.app_context():
        text = record_summary.source_text(db.session.get(PortfolioEvidence, eid))
    assert "實習成果" in text


def test_drive_link_not_readable():
    item = SimpleNamespace(file_path=None, external_url="https://drive.google.com/file/d/x/view")
    with pytest.raises(record_summary.SummaryError, match="請下載後上傳"):
        record_summary.source_text(item)


def test_draft_shows_and_does_not_save(tmp_path, fake_ai):
    app, client, pid, eid = setup(tmp_path)
    page = client.post(f"/student/portfolio/{pid}/summarize",
                       data={"action": "analyze", "evidence_id": eid}).get_data(as_text=True)
    assert "假AI摘要內容" in page and "這是 AI 依你的檔案推測" in page
    with app.app_context():
        assert db.session.get(Portfolio, pid).description == "原本的說明"


def test_save_writes_fields_as_draft(tmp_path, fake_ai):
    app, client, pid, eid = setup(tmp_path)
    response = client.post(f"/student/portfolio/{pid}/summarize",
                           data={"action": "save", "summary": "我改的摘要", "highlights": "我改的重點",
                                 "learned": "我改的心得"})
    assert response.status_code == 302 and f"/student/portfolio/{pid}/edit" in response.headers["Location"]
    with app.app_context():
        portfolio = db.session.get(Portfolio, pid)
        assert (portfolio.description, portfolio.achievement, portfolio.learned) == ("我改的摘要", "我改的重點", "我改的心得")
        assert portfolio.status == "draft"
        assert AuditLog.query.filter_by(action="portfolio.ai_summary_saved").count() == 1
    assert "確認" in client.get(f"/student/portfolio/{pid}/edit").get_data(as_text=True)


def test_redacts_before_ai(tmp_path, fake_ai):
    _, client, pid, eid = setup(tmp_path, text="報告人合成student 完成實習")
    client.post(f"/student/portfolio/{pid}/summarize", data={"action": "analyze", "evidence_id": eid})
    assert fake_ai and "合成student" not in fake_ai[0]


def test_ai_unavailable_message(tmp_path, monkeypatch):
    _, client, pid, eid = setup(tmp_path)

    def boom(*args, **kwargs):
        raise AIUnavailable("停用")
    monkeypatch.setattr(ai_gateway, "generate_json", boom)
    response = client.post(f"/student/portfolio/{pid}/summarize", data={"action": "analyze", "evidence_id": eid})
    assert response.status_code == 200
    assert "AI" in response.get_data(as_text=True) and "無法" in response.get_data(as_text=True) or "還沒有開啟" in response.get_data(as_text=True)


def test_other_category_404(tmp_path):
    _, client, pid, _ = setup(tmp_path, category="award")
    assert client.get(f"/student/portfolio/{pid}/summarize").status_code == 404


def test_other_student_404(tmp_path):
    # 共用的 owned_portfolio 對別人的經歷回 403（不存在才回 404），這裡沿用，確認進不去
    app, _, pid, _ = setup(tmp_path)
    assert login(app, "other_syn").get(f"/student/portfolio/{pid}/summarize").status_code in (403, 404)
