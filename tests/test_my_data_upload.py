"""「我的資料」改版：上傳上限 30MB、實習與學習檔案可傳簡報檔。資料僅為測試資料。"""
import io

from app.extensions import db
from app.models import Portfolio, PortfolioEvidence, User
from tests.test_cloud_storage_routes import login, make_app


def make_record(app, category):
    with app.app_context():
        student = User.query.filter_by(username="student_syn").one()
        portfolio = Portfolio(student_id=student.id, title="合成經歷", category=category)
        db.session.add(portfolio)
        db.session.commit()
        return portfolio.id


def post_pptx(client, portfolio_id):
    return client.post(f"/student/portfolio/{portfolio_id}/evidence",
                       data={"file": (io.BytesIO(b"fake pptx"), "report.pptx")},
                       content_type="multipart/form-data")


def test_internship_accepts_pptx(tmp_path):
    app = make_app(tmp_path)
    portfolio_id = make_record(app, "internship")
    response = post_pptx(login(app), portfolio_id)
    assert response.status_code == 302
    with app.app_context():
        assert PortfolioEvidence.query.filter_by(portfolio_id=portfolio_id).count() == 1


def test_activity_rejects_pptx(tmp_path):
    app = make_app(tmp_path)
    portfolio_id = make_record(app, "activity")
    response = post_pptx(login(app), portfolio_id)
    assert response.status_code == 400


def test_default_upload_limit_is_30mb(tmp_path, monkeypatch):
    monkeypatch.delenv("MAX_CONTENT_LENGTH_MB", raising=False)
    app = make_app(tmp_path)
    assert app.config["MAX_CONTENT_LENGTH"] == 30 * 1024 * 1024


def test_too_large_page_suggests_cloud_link(tmp_path):
    app = make_app(tmp_path)
    app.config["MAX_CONTENT_LENGTH"] = 1024 * 1024
    portfolio_id = make_record(app, "internship")
    response = login(app).post(f"/student/portfolio/{portfolio_id}/evidence",
                               data={"file": (io.BytesIO(b"x" * (2 * 1024 * 1024)), "big.pptx")},
                               content_type="multipart/form-data")
    assert response.status_code == 413
    assert "上傳到雲端硬碟後貼連結" in response.get_data(as_text=True)
