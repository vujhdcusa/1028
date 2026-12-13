"""「我的資料」總覽頁與功能開關。資料僅為測試資料。"""
import re
from datetime import datetime

from app.extensions import db
from app.models import Portfolio, SystemSetting, User
from app.services import feature_switches
from app.services.my_data_service import my_data_cards
from tests.test_cloud_storage_routes import login, make_app


def _student():
    return User.query.filter_by(username="student_syn").one()


def _main_nav_href(html, label="我的資料"):
    match = re.search(r'<a href="([^"]+)"[^>]*>' + label + "</a>", html)
    return match.group(1) if match else None


def test_cards_grouped_by_ministry_blocks(tmp_path):
    app = make_app(tmp_path)
    with app.test_request_context():
        groups = my_data_cards(_student())
        assert [g["group"] for g in groups] == ["修課紀錄", "課程學習成果", "多元表現"]
        assert [[c["label"] for c in g["cards"]] for g in groups] == [
            ["成績單"], ["學習檔案", "專題作品", "實習"], ["證照", "競賽", "獎狀", "活動・幹部・服務"]]
        for card in groups[1]["cards"]:
            assert set(card) == {"key", "label", "count", "latest", "href", "add_href"}
            assert card["count"] == 0 and card["latest"] is None


def test_card_count_and_latest(tmp_path):
    app = make_app(tmp_path)
    with app.test_request_context():
        student = _student()
        db.session.add(Portfolio(student_id=student.id, title="測試舊實習", category="internship",
                                 created_at=datetime(2026, 1, 1)))
        db.session.add(Portfolio(student_id=student.id, title="測試新實習", category="internship",
                                 created_at=datetime(2026, 5, 1)))
        db.session.add(Portfolio(student_id=student.id, title="測試服務", category="service"))
        db.session.add(Portfolio(student_id=student.id, title="測試幹部", category="leadership"))
        db.session.commit()
        cards = {c["key"]: c for g in my_data_cards(student) for c in g["cards"]}
        assert cards["internship"]["count"] == 2
        assert cards["internship"]["latest"] == "測試新實習"
        assert cards["activity_group"]["count"] == 2
        assert cards["activity_group"]["href"] == "/student/portfolio"
        assert cards["activity_group"]["add_href"] == "/student/portfolio/new"


def test_overview_page_renders_for_demo_student(tmp_path):
    app = make_app(tmp_path)
    response = login(app).get("/student/my-data")
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "課程學習成果" in html and "還沒有，點這裡新增" in html


def test_switch_defaults_on(tmp_path):
    app = make_app(tmp_path)
    with app.app_context():
        assert feature_switches.is_enabled("my_data_overview") is True
        assert feature_switches.is_enabled("two_factor") is False
    html = login(app).get("/student/my-data").get_data(as_text=True)
    assert _main_nav_href(html) == "/student/my-data"
    assert ">總覽</a>" in html and ">獎狀</a>" in html


def test_switch_off_restores_old_tabs(tmp_path):
    app = make_app(tmp_path)
    with app.app_context():
        db.session.add(SystemSetting(key="show_my_data_overview", value="0"))
        db.session.commit()
    client = login(app)
    response = client.get("/student/my-data")
    assert response.status_code == 302 and response.headers["Location"].endswith("/student/learning-profile")
    html = client.get("/student/learning-profile").get_data(as_text=True)
    assert _main_nav_href(html) == "/student/learning-profile"
    assert ">總覽</a>" not in html


def test_switch_read_error_returns_false(tmp_path, monkeypatch):
    from sqlalchemy.exc import SQLAlchemyError
    app = make_app(tmp_path)
    with app.app_context():
        def boom(*args, **kwargs):
            raise SQLAlchemyError("測試用的資料庫錯誤")
        monkeypatch.setattr(SystemSetting, "query", type("Q", (), {"filter_by": boom}))
        assert feature_switches.is_enabled("my_data_overview") is False


def test_old_switch_save_logs_off_to_on(tmp_path):
    from app.models import AuditLog
    app = make_app(tmp_path)
    with app.app_context():
        admin = User.query.filter_by(username="admin_syn").one()
        assert feature_switches.save("two_factor", True, admin) is True
        db.session.commit()
        log = AuditLog.query.filter_by(action="system.two_factor_switch").one()
        assert log.detail_json == {"from": False, "to": True}


def _current_labels(html):
    import re
    return re.findall(r'<a href="[^"]*" aria-current="[^"]*">([^<]+)</a>', html)


def test_filtered_list_pages_keep_my_data_nav_lit(tmp_path):
    """清單篩選頁（實習、學習檔案、獎狀分類）也要讓「我的資料」與子分頁亮起。資料僅為測試資料。"""
    from tests.test_cloud_storage_routes import login, make_app
    app = make_app(tmp_path)
    client = login(app)
    for category in ("internship", "coursework", "award"):
        html = client.get(f"/student/portfolio?category={category}").get_data(as_text=True)
        assert 'aria-label="我的資料的分類"' in html, category
        labels = _current_labels(html)
        lit = {"internship": "實習", "coursework": "學習檔案", "award": "活動與經歷"}[category]
        assert "我的資料" in labels and lit in labels, (category, labels)
        if category != "award":
            assert "活動與經歷" not in labels, (category, labels)
    html = client.get("/student/portfolio?category=project").get_data(as_text=True)
    assert "專題與作品集" in _current_labels(html)


def test_summary_and_project_analysis_pages_keep_nav_lit(tmp_path):
    from tests.test_cloud_storage_routes import login, make_app
    app = make_app(tmp_path)
    with app.app_context():
        student = _student()
        ids = {}
        for category in ("internship", "project"):
            record = Portfolio(student_id=student.id, title=f"合成{category}", category=category)
            db.session.add(record)
            db.session.flush()
            ids[category] = record.id
        db.session.commit()
    client = login(app)
    html = client.get(f"/student/portfolio/{ids['internship']}/summarize").get_data(as_text=True)
    assert {"我的資料", "實習"} <= set(_current_labels(html))
    html = client.get(f"/student/portfolio/{ids['project']}/analyze").get_data(as_text=True)
    assert {"我的資料", "專題與作品集"} <= set(_current_labels(html))


def test_awards_page_nav_when_overview_switched_off(tmp_path):
    from tests.test_cloud_storage_routes import login, make_app
    app = make_app(tmp_path)
    with app.app_context():
        db.session.add(SystemSetting(key="show_my_data_overview", value="0"))
        db.session.commit()
    html = login(app).get("/student/awards").get_data(as_text=True)
    assert {"我的資料", "活動與經歷"} <= set(_current_labels(html))


def test_ai_source_pick_fieldset_cannot_overflow(tmp_path):
    """V3：長網址不能撐破手機版面。只能檢查標記與樣式規則（不啟動伺服器、不量寬度）。"""
    from pathlib import Path
    from tests.test_cloud_storage_routes import login, make_app
    app = make_app(tmp_path)
    with app.app_context():
        student = _student()
        record = Portfolio(student_id=student.id, title="合成實習", category="internship")
        db.session.add(record)
        db.session.flush()
        from app.models import PortfolioEvidence
        db.session.add(PortfolioEvidence(portfolio_id=record.id, evidence_type="link", display_name="長網址",
                                         external_url="https://drive.google.com/file/d/" + "A" * 120 + "/view"))
        db.session.commit()
        record_id = record.id
    html = login(app).get(f"/student/portfolio/{record_id}/summarize").get_data(as_text=True)
    assert 'class="source-pick"' in html
    css = (Path(app.root_path) / "static" / "css" / "design-system.css").read_text(encoding="utf-8")
    rule = css[css.index("fieldset.source-pick {"):]
    assert "min-width: 0" in rule.split("}")[0] and "overflow-wrap: anywhere" in rule.split("fieldset.source-pick label")[1].split("}")[0]


def test_award_card_latest_falls_back_to_reason_then_default(tmp_path):
    from app.models import SchoolAwardRecord
    app = make_app(tmp_path)
    with app.test_request_context():
        student = _student()
        reason = "參加合成校慶活動表現優良，特予嘉獎一次以資鼓勵"
        db.session.add(SchoolAwardRecord(student_id=student.id, record_key="a", record_type="reward", name="",
                                         count=1, reason=reason, date="114/10/01"))
        db.session.commit()
        cards = {c["key"]: c for g in my_data_cards(student) for c in g["cards"]}
        assert cards["award"]["latest"] == reason[:20]
        SchoolAwardRecord.query.update({"reason": ""})
        db.session.commit()
        cards = {c["key"]: c for g in my_data_cards(student) for c in g["cards"]}
        assert cards["award"]["latest"] == "學校獎勵"


def test_award_card_latest_uses_competition_title_when_only_evidence(tmp_path):
    from app.models import PortfolioEvidence
    app = make_app(tmp_path)
    with app.test_request_context():
        student = _student()
        contest = Portfolio(student_id=student.id, title="校內程式設計比賽", category="competition")
        db.session.add(contest)
        db.session.flush()
        db.session.add(PortfolioEvidence(portfolio_id=contest.id, evidence_type="file", display_name="award.png",
                                         file_path="x/award.png", is_available=True))
        db.session.commit()
        cards = {c["key"]: c for g in my_data_cards(student) for c in g["cards"]}
        assert cards["award"]["count"] == 1
        assert "校內程式設計比賽" in cards["award"]["latest"]


def test_r2_internship_and_coursework_list_like_project(tmp_path):
    """走查 R2：實習、學習檔案清單頁首直接放新增，不放獎懲缺曠匯入與第二標題；分頁列多兩格。"""
    from tests.test_cloud_storage_routes import login, make_app
    app = make_app(tmp_path)
    client = login(app)
    for category, label, button in (("internship", "實習", "企業實習"), ("coursework", "學習檔案", "課程學習成果")):
        html = client.get(f"/student/portfolio?category={category}").get_data(as_text=True)
        assert f"＋ 新增{button}</a>" in html, category
        assert "從學校獎懲記錄匯入" not in html and "從學校缺曠課記錄匯入" not in html
        assert "<h2>活動與經歷</h2>" not in html
        import re
        assert re.search(rf'category={category}"[^>]*>{label}</a>', html), category
    html = client.get("/student/portfolio").get_data(as_text=True)
    assert "從學校獎懲記錄匯入" in html and "<h2>活動與經歷</h2>" in html


def test_r2_extra_tabs_only_when_overview_on(tmp_path):
    from tests.test_cloud_storage_routes import login, make_app
    app = make_app(tmp_path)
    with app.app_context():
        db.session.add(SystemSetting(key="show_my_data_overview", value="0"))
        db.session.commit()
    html = login(app).get("/student/portfolio?category=internship").get_data(as_text=True)
    assert "category=coursework\">學習檔案</a>" not in html
    assert "活動與經歷" in _current_labels(html)


def test_r2_mobile_subnav_is_single_scroll_row():
    from pathlib import Path
    css = Path("app/static/css/student-v2/shell.css").read_text(encoding="utf-8")
    assert "repeat(auto-fit, minmax(6.5em" not in css
    assert "student-my-data" in css and "student-awards" in css
