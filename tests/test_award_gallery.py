"""獎狀頁：獎勵紀錄、競賽與活動的圖片佐證、自己新增的獎狀經歷，三個來源放在同一頁。資料僅為測試資料。"""
from app.extensions import db
from app.models import Portfolio, PortfolioEvidence, SchoolAwardRecord, User
from app.services.award_gallery import award_gallery
from tests.test_cloud_storage_routes import login, make_app


def _student(app, username="student_syn"):
    return User.query.filter_by(username=username).one()


def _reward(student_id, reason, record_type="reward", key="k1"):
    return SchoolAwardRecord(student_id=student_id, record_key=key, record_type=record_type,
                             name="嘉獎", count=1, reason=reason, date="114/10/01")


def _seed(app):
    with app.app_context():
        student = _student(app)
        db.session.add(_reward(student.id, "合成獎勵原因", key="k1"))
        db.session.add(_reward(student.id, "合成懲處原因", "punishment", key="k2"))
        contest = Portfolio(student_id=student.id, title="合成競賽", category="competition")
        award = Portfolio(student_id=student.id, title="合成獎狀經歷", category="award")
        db.session.add_all([contest, award])
        db.session.flush()
        db.session.add(PortfolioEvidence(portfolio_id=contest.id, evidence_type="file", display_name="獎狀照.png",
                                         file_path="x/獎狀照.png", is_available=True))
        db.session.add(PortfolioEvidence(portfolio_id=contest.id, evidence_type="file", display_name="已刪.png",
                                         file_path="x/del.png", is_available=True,
                                         deleted_at=__import__("datetime").datetime(2026, 1, 1)))
        db.session.add(PortfolioEvidence(portfolio_id=contest.id, evidence_type="file", display_name="講義.docx",
                                         file_path="x/a.docx", is_available=True))
        db.session.commit()
        return contest.id


def test_gallery_three_sources(tmp_path):
    app = make_app(tmp_path)
    _seed(app)
    with app.app_context():
        data = award_gallery(_student(app))
        assert len(data["rewards"]) == 1 and len(data["evidence"]) == 1 and len(data["own"]) == 1
        assert data["count"] == 3
    page = login(app).get("/student/awards").get_data(as_text=True)
    assert "合成獎勵原因" in page
    assert "合成懲處原因" not in page
    assert "新增一張獎狀" in page and "/student/portfolio/new?category=award" in page


def test_gallery_only_own_records(tmp_path):
    app = make_app(tmp_path)
    with app.app_context():
        other = _student(app, "other_syn")
        db.session.add(_reward(other.id, "別人的獎勵原因"))
        db.session.commit()
        assert award_gallery(_student(app))["count"] == 0
    page = login(app).get("/student/awards").get_data(as_text=True)
    assert "別人的獎勵原因" not in page


def test_awards_page_links_back(tmp_path):
    app = make_app(tmp_path)
    contest_id = _seed(app)
    page = login(app).get("/student/awards").get_data(as_text=True)
    assert f"/student/portfolio/{contest_id}/edit" in page
    assert "獎狀照.png" in page and "講義.docx" not in page and "已刪.png" not in page
