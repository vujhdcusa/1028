"""獎狀頁：獎勵紀錄、競賽與活動的圖片佐證、自己新增的獎狀經歷，三個來源放在同一頁。資料僅為測試資料。"""
from datetime import datetime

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
                                         deleted_at=datetime(2026, 1, 1)))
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


def test_gallery_excludes_others_deleted_and_unavailable(tmp_path):
    app = make_app(tmp_path)
    with app.app_context():
        mine, other = _student(app), _student(app, "other_syn")
        theirs = Portfolio(student_id=other.id, title="別人的競賽", category="competition")
        theirs_award = Portfolio(student_id=other.id, title="別人的獎狀", category="award")
        gone = Portfolio(student_id=mine.id, title="已刪經歷", category="competition", deleted_at=datetime(2026, 1, 1))
        gone_award = Portfolio(student_id=mine.id, title="已刪獎狀", category="award", deleted_at=datetime(2026, 1, 1))
        live = Portfolio(student_id=mine.id, title="我的競賽", category="competition")
        db.session.add_all([theirs, theirs_award, gone, gone_award, live])
        db.session.flush()
        for portfolio, name, available in ((theirs, "別人圖.png", True), (gone, "刪經歷圖.png", True),
                                           (live, "不可用.png", False), (live, "正常.png", True)):
            db.session.add(PortfolioEvidence(portfolio_id=portfolio.id, evidence_type="file", display_name=name,
                                             file_path="x/" + name, is_available=available))
        db.session.commit()
        data = award_gallery(mine)
        assert [item.display_name for item, _ in data["evidence"]] == ["正常.png"]
        assert data["own"] == [] and data["count"] == 1
    page = login(app).get("/student/awards").get_data(as_text=True)
    for text in ("別人圖.png", "別人的獎狀", "刪經歷圖.png", "不可用.png", "已刪獎狀"):
        assert text not in page
    assert "正常.png" in page


def test_imported_award_not_counted_twice(tmp_path):
    """獎懲匯入會同時建一筆經歷；獎狀頁不能把同一筆算兩次。"""
    app = make_app(tmp_path)
    with app.app_context():
        student = _student(app)
        imported = Portfolio(student_id=student.id, title="匯入的嘉獎", category="award", source="award_record")
        linked = Portfolio(student_id=student.id, title="連到獎勵的經歷", category="award")
        mine = Portfolio(student_id=student.id, title="自己加的獎狀", category="award")
        db.session.add_all([imported, linked, mine])
        db.session.flush()
        reward = _reward(student.id, "合成獎勵原因")
        reward.portfolio_id = linked.id
        db.session.add(reward)
        db.session.commit()
        data = award_gallery(student)
        assert [p.title for p in data["own"]] == ["自己加的獎狀"]
        assert data["count"] == 2


def test_activity_photos_only_listed_when_name_looks_like_award(tmp_path):
    app = make_app(tmp_path)
    with app.app_context():
        student = _student(app)
        contest = Portfolio(student_id=student.id, title="合成競賽", category="competition")
        activity = Portfolio(student_id=student.id, title="合成活動", category="activity")
        db.session.add_all([contest, activity])
        db.session.flush()
        for owner, name in ((contest, "比賽現場.png"), (activity, "營隊合照.jpg"), (activity, "感謝狀.jpg"),
                            (activity, "結業證書.pdf"), (activity, "優良獎.png"), (activity, "狀況說明.png"), (activity, "現狀.jpg")):
            db.session.add(PortfolioEvidence(portfolio_id=owner.id, evidence_type="file", display_name=name,
                                             file_path=f"x/{name}", is_available=True))
        db.session.commit()
        names = {item.display_name for item, _portfolio in award_gallery(student)["evidence"]}
        assert names == {"比賽現場.png", "感謝狀.jpg", "結業證書.pdf", "優良獎.png"}  # 走查 W6：單獨的「狀」不算
