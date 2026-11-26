"""11-26 使用者：經歷依類別有不同的填寫頁（例如競賽能上傳獎狀）。僅為測試資料。"""
import io

from app.models import Portfolio, PortfolioEvidence
from tests.test_student_portfolio import login, portfolio_app


def _form(category="competition", **extra):
    return {"category": category, "title": "校內程式設計比賽", "school_year": "3", "achievement": "佳作", **extra}


def test_new_form_shows_category_specific_labels_and_upload(tmp_path):
    app = portfolio_app(tmp_path)
    client = app.test_client(); login(client)
    import json
    import re
    page = client.get("/student/portfolio/new?category=competition").get_data(as_text=True)
    assert 'enctype="multipart/form-data"' in page
    assert "獎狀照片或 PDF（選填）" in page and "得獎名次" in page and "競賽名稱" in page
    assert 'name="evidence_file"' in page and "data-cat-texts" in page
    texts = json.loads(re.search(r'data-cat-texts>(.*?)</script>', page, re.S).group(1))
    assert texts["service"]["ach"] == "服務時數" and texts["leadership"]["title"] == "職務名稱"  # 切換類別用的文字


def test_create_competition_with_award_file(tmp_path):
    app = portfolio_app(tmp_path)
    client = app.test_client(); login(client)
    data = _form(evidence_file=(io.BytesIO(b"%PDF-1.4 fake award"), "award.pdf"))
    response = client.post("/student/portfolio", data=data, content_type="multipart/form-data")
    assert response.status_code == 302
    with app.app_context():
        record = Portfolio.query.filter_by(title="校內程式設計比賽").one()
        assert record.category == "competition" and record.achievement == "佳作"
        files = PortfolioEvidence.query.filter_by(portfolio_id=record.id).all()
        assert len(files) == 1 and files[0].display_name == "award.pdf" and files[0].file_path


def test_create_without_file_still_works(tmp_path):
    app = portfolio_app(tmp_path)
    client = app.test_client(); login(client)
    assert client.post("/student/portfolio", data=_form(category="service", title="圖書館志工")).status_code == 302
    with app.app_context():
        record = Portfolio.query.filter_by(title="圖書館志工").one()
        assert PortfolioEvidence.query.filter_by(portfolio_id=record.id).count() == 0


def test_bad_file_type_keeps_form_and_creates_nothing(tmp_path):
    app = portfolio_app(tmp_path)
    client = app.test_client(); login(client)
    data = _form(evidence_file=(io.BytesIO(b"MZ"), "virus.exe"))
    page = client.post("/student/portfolio", data=data, content_type="multipart/form-data").get_data(as_text=True)
    assert "附的檔案格式不支援" in page
    with app.app_context():
        assert Portfolio.query.filter_by(title="校內程式設計比賽").count() == 0


def test_edit_can_attach_award_file(tmp_path):
    app = portfolio_app(tmp_path)
    client = app.test_client(); login(client)
    client.post("/student/portfolio", data=_form())
    with app.app_context():
        pid = Portfolio.query.filter_by(title="校內程式設計比賽").one().id
    page = client.get(f"/student/portfolio/{pid}/edit").get_data(as_text=True)
    assert "獎狀照片或 PDF（選填）" in page
    data = _form(evidence_file=(io.BytesIO(b"\x89PNG\r\n\x1a\nfake"), "award.png"))
    assert client.post(f"/student/portfolio/{pid}/edit", data=data, content_type="multipart/form-data").status_code == 302
    with app.app_context():
        assert PortfolioEvidence.query.filter_by(portfolio_id=pid).count() == 1
