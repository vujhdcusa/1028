"""12-01 晚深度實測找到的問題（docs/05_交接與專案管理/深度實測報告_2026-12-01_晚.md）修正後的回歸測試。"""
import runpy
from pathlib import Path

from app import create_app
from app.extensions import db

ROOT = Path(__file__).resolve().parents[1]


def _demo_app():
    seed = runpy.run_path(str(ROOT / "scripts" / "run_demo.py"), run_name="deep_test_1201")["seed"]
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite://", "TESTING": True})
    return app, seed


def test_grade_prefix_is_ignored_when_matching_course_names():
    """第 1 項：成績單印「一年國文」，科目表寫「國文」，要認得是同一門課；「一年級」開頭的不動。"""
    from app.services.eligibility_service import normalize_course_name
    assert normalize_course_name("一年國文") == normalize_course_name("國文")
    assert normalize_course_name("二年體育") == normalize_course_name("體育")
    assert normalize_course_name("一年級導師時間") == "一年級導師時間"


def test_senior_demo_courses_follow_the_demo_transcript_terms():
    """第 1 項：張小華的課照展示用成績單的學期排，再傳那份成績單時同學期同課名會對上，學分不會超過門檻太多。"""
    from app.content.demo_senior_courses import SENIOR_TRANSCRIPT_COURSES
    from app.models import LearningCourseRecord, User
    from app.services.graduation_check_service import course_term_key, credit_status
    app, seed = _demo_app()
    with app.app_context():
        db.create_all()
        seed()
        senior = User.query.filter_by(username="111534903").one()
        status = credit_status(senior)
        assert status["unmatched"] == [] and status["duplicates"] == []
        assert status["earned"]["required"] <= status["needed"]["required"]
        assert status["earned"]["total"] <= status["needed"]["total"]
        keys = {course_term_key(c, 111) for c in LearningCourseRecord.query.filter_by(student_id=senior.id)}
        # 成績單上的「一年國文（專一上）」要對得上示範資料的「國文（專一上）」
        probe = LearningCourseRecord(school_year=1, semester="上", course_name="一年國文")
        assert course_term_key(probe, 111) in keys
        assert len(SENIOR_TRANSCRIPT_COURSES) >= 70


def test_low_relation_only_moves_unrelated_programs_back():
    """第 3 項：只有學群關聯較低、或系名明顯是別的領域的科系排到後面；本科系、看不出學生科別時都不動。"""
    from types import SimpleNamespace
    from app.services.matching_service import low_relation
    nursing, engineering = SimpleNamespace(department_name="護理系護理組"), SimpleNamespace(department_name="資訊工程系")
    assert low_relation(engineering, False) is True
    assert low_relation(nursing, None) is True
    assert low_relation(engineering, None) is False
    assert low_relation(engineering, True) is False
    assert low_relation(nursing, False, home_major=True) is False
    assert low_relation(nursing, None, student_known=False) is False


def test_matching_ranks_home_major_before_unrelated_programs():
    """第 3 項：資管科專五學生的推薦排序，第 1 名要是資訊相關科系，美容系、護理系不能排在資管系前面。"""
    from app.models import User
    app, seed = _demo_app()
    with app.app_context():
        db.create_all()
        seed()
        client = app.test_client()
        with client.session_transaction() as session:
            session["user_id"] = User.query.filter_by(username="111534903").one().id
        html = client.get("/student/matching").get_data(as_text=True)
        assert "資訊管理系" in html
        first_im = html.index("資訊管理系")
        for unrelated in ("美容系", "護理系"):
            assert unrelated not in html or html.index(unrelated) > first_im, unrelated


def test_unselected_program_does_not_link_to_missing_autobiography_page():
    """第 4 項：還沒設成目標的校系沒有自傳頁，「去補」不能連過去（原本是找不到這一頁）。"""
    import re
    from app.models import StudentTarget, User
    app, seed = _demo_app()
    with app.app_context():
        db.create_all()
        seed()
        senior = User.query.filter_by(username="111534903").one()
        selected = {t.rule_version_id for t in StudentTarget.query.filter_by(student_id=senior.id)}
        client = app.test_client()
        with client.session_transaction() as session:
            session["user_id"] = senior.id
        html = client.get("/student/matching").get_data(as_text=True)
        linked = {int(n) for n in re.findall(r"/student/autobiography\?program_id=(\d+)", html)}
        assert linked <= selected


def test_locate_lists_templates_rendered_by_helper_functions():
    """第 6 項：自傳頁、成績單確認頁的畫面由輔助函式產生，「貼網址找程式」也要列得出模板；外站網址不當成本系統。"""
    from app.routes.admin_maintenance import locate
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite://", "TESTING": True})
    with app.test_request_context("/admin/maintenance"):
        found = locate("/student/autobiography?program_id=24")
        assert found["title"] == "寫自傳"
        assert any(t["rel"].endswith("student_autobiography.html") for t in found["templates"])
        review = locate("/student/learning-profile/documents/3/review")
        assert any(t["rel"].endswith("learning_profile_review.html") for t in review["templates"])
        assert locate("https://google.com/") is None
        assert locate("http://localhost/student/dashboard") is not None


def test_assistant_answers_how_to_questions_without_ai():
    """第 7 項：怎麼打包、上傳的檔案在哪、缺曠規定、適合報哪間，系統直接回答，不交給 AI。"""
    from app.models import User
    from app.services.assistant_agent_service import guide_answer
    app, seed = _demo_app()
    with app.app_context():
        db.create_all()
        seed()
        senior = User.query.filter_by(username="111534903").one()
        answer, _sources, _steps, links = guide_answer(senior, "怎麼打包備審資料")
        assert "產出備審資料" in answer and "打包 ZIP" in answer and links[0]["url"] == "/student/workbench"
        answer, *_ = guide_answer(senior, "我剛剛上傳的成績單在哪裡？")
        assert "我的檔案" in answer
        answer, *_ = guide_answer(senior, "缺曠太多會怎樣")
        assert "缺曠記錄" in answer
        answer, sources, _steps, _links = guide_answer(senior, "我適合哪間學校")
        assert "資訊" in answer and "康寧" not in answer and "美容" not in answer
        assert sources[0]["url"] == "/student/matching"
        assert guide_answer(senior, "畢業門檻要幾張證照？") is None
        teacher = User.query.filter_by(username="teacher01").one()
        assert guide_answer(teacher, "怎麼打包備審資料") is None


def test_search_finds_own_credentials_and_target_programs():
    """第 19 項：搜「證照」列出自己的證照；搜「北商」找到自己的目標校系。"""
    from app.models import User
    app, seed = _demo_app()
    with app.app_context():
        db.create_all()
        seed()
        client = app.test_client()
        with client.session_transaction() as session:
            session["user_id"] = User.query.filter_by(username="111534903").one().id
        kinds = [row[0] for row in client.get("/student/search?q=證照&format=json").get_json()["results"]]
        assert kinds.count("證照") >= 3
        results = client.get("/student/search?q=北商&format=json").get_json()["results"]
        assert any(row[0] == "目標校系" and "臺北商業大學" in row[1] for row in results)
        assert client.get("/student").status_code == 302
