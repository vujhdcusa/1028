"""「我的資料」改版：上傳上限 30MB、實習與學習檔案可傳簡報檔。資料僅為測試資料。"""
import io
from datetime import date

from app.extensions import db
from app.models import Portfolio, PortfolioEvidence, StudentProfile, User
from app.services.journey_service import academic_year_of
from tests.test_cloud_storage_routes import login, make_app

GRADE3_ADMISSION_YEAR = academic_year_of(date.today()) - 2


def make_record(app, category):
    with app.app_context():
        student = User.query.filter_by(username="student_syn").one()
        portfolio = Portfolio(student_id=student.id, title="合成經歷", category=category)
        db.session.add(portfolio)
        db.session.commit()
        return portfolio.id


def add_profile(app):
    """補上入學學年度，表單才不會被年級檢查擋下。"""
    with app.app_context():
        student = User.query.filter_by(username="student_syn").one()
        db.session.add(StudentProfile(user_id=student.id, student_no="111534100", class_name="資管科三甲",
                                      admission_year=GRADE3_ADMISSION_YEAR))
        db.session.commit()


def post_pptx(client, portfolio_id):
    return client.post(f"/student/portfolio/{portfolio_id}/evidence",
                       data={"file": (io.BytesIO(b"PK\x03\x04fake pptx"), "report.pptx")},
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
    client = login(app)
    response = post_pptx(client, portfolio_id)
    # 12-02 走查第 24 項：擋下後回編輯頁並說明可以傳的格式
    assert response.status_code == 302
    assert "檔案格式不支援" in client.get(response.location).get_data(as_text=True)
    with app.app_context():
        assert PortfolioEvidence.query.filter_by(portfolio_id=portfolio_id).count() == 0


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


def test_new_form_internship_with_pptx(tmp_path):
    app = make_app(tmp_path)
    add_profile(app)
    client = login(app)
    response = client.post("/student/portfolio", data={
        "title": "合成實習", "category": "internship", "school_year": "2", "semester": "1",
        "evidence_file": (io.BytesIO(b"PK\x03\x04fake pptx"), "report.pptx")},
        content_type="multipart/form-data")
    assert response.status_code == 302
    with app.app_context():
        assert PortfolioEvidence.query.filter_by(display_name="report.pptx").count() == 1


def test_coursework_accepts_pptx(tmp_path):
    app = make_app(tmp_path)
    portfolio_id = make_record(app, "coursework")
    assert post_pptx(login(app), portfolio_id).status_code == 302


def test_edit_changing_to_activity_rejects_pptx(tmp_path):
    app = make_app(tmp_path)
    add_profile(app)
    portfolio_id = make_record(app, "internship")
    response = login(app).post(f"/student/portfolio/{portfolio_id}/edit", data={
        "title": "合成經歷", "category": "activity", "school_year": "2", "semester": "1",
        "evidence_file": (io.BytesIO(b"PK\x03\x04fake pptx"), "report.pptx")},
        content_type="multipart/form-data")
    assert response.status_code == 400
    assert "格式不支援" in response.get_data(as_text=True)
    with app.app_context():
        assert PortfolioEvidence.query.filter_by(portfolio_id=portfolio_id).count() == 0


def test_too_large_page_number_follows_setting(tmp_path):
    app = make_app(tmp_path)
    app.config["MAX_CONTENT_LENGTH"] = 1024 * 1024
    portfolio_id = make_record(app, "internship")
    response = login(app).post(f"/student/portfolio/{portfolio_id}/evidence",
                               data={"file": (io.BytesIO(b"x" * (2 * 1024 * 1024)), "big.pptx")},
                               content_type="multipart/form-data")
    assert "1MB" in response.get_data(as_text=True)
