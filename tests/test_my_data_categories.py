"""「我的資料」改版：新分類（實習、學習檔案、獎狀）要被準備度與備審認得。資料僅為測試資料。"""
from types import SimpleNamespace

from app.extensions import db
from app.models import AdmissionProgram, Portfolio, StudentTarget, User
from app.services import package_exclusion
from app.services.gap_service import _summarize
from tests.test_cloud_storage_routes import login, make_app


def _record(category, title="測試資料"):
    return SimpleNamespace(category=category, title=title)


def test_portfolio_keys_maps_new_categories():
    assert {"internship", "project"} <= package_exclusion.portfolio_keys(_record("internship"))
    assert "project" in package_exclusion.portfolio_keys(_record("coursework"))
    assert "competition" in package_exclusion.portfolio_keys(_record("award"))


def test_summarize_counts_new_categories_without_error():
    result = _summarize([], [], [_record("internship"), _record("award")])
    assert result["project_count"] >= 1
    assert result["totals"]["competition"] >= 1


def test_gap_page_with_internship_record(tmp_path):
    app = make_app(tmp_path)
    with app.app_context():
        student = User.query.filter_by(username="student_syn").one()
        program = AdmissionProgram(program_code="TEST-NEW", admission_year=116, school_name="測試大學",
                                   department_name="資訊管理系", admission_category="測試入學", status="published")
        db.session.add(program)
        db.session.flush()
        db.session.add(StudentTarget(student_id=student.id, rule_version_id=program.id))
        db.session.add(Portfolio(student_id=student.id, title="測試實習", category="internship",
                                 status="confirmed"))
        db.session.commit()
        program_id = program.id
    response = login(app).get(f"/student/targets/{program_id}")
    assert response.status_code == 200


def _add_records(app, *pairs):
    with app.app_context():
        student = User.query.filter_by(username="student_syn").one()
        for category, title in pairs:
            db.session.add(Portfolio(student_id=student.id, title=title, category=category, status="confirmed"))
        db.session.commit()


def test_list_filters_internship(tmp_path):
    app = make_app(tmp_path)
    _add_records(app, ("internship", "測試實習甲"), ("activity", "測試活動乙"))
    html = login(app).get("/student/portfolio?category=internship").get_data(as_text=True)
    assert "測試實習甲" in html
    assert "測試活動乙" not in html


def test_unknown_category_falls_back_to_default_list(tmp_path):
    app = make_app(tmp_path)
    _add_records(app, ("internship", "測試實習甲"), ("activity", "測試活動乙"), ("project", "測試專題丙"))
    response = login(app).get("/student/portfolio?category=nonsense")
    html = response.get_data(as_text=True)
    assert response.status_code == 200
    assert "測試活動乙" in html and "測試實習甲" in html
    assert "測試專題丙" not in html


def test_new_form_preselects_coursework(tmp_path):
    app = make_app(tmp_path)
    html = login(app).get("/student/portfolio/new?category=coursework").get_data(as_text=True)
    import re
    # 12-01 使用者：課程學習成果用自己的表單，類別固定、不出現其他類別的選單
    tag = re.search(r'<input[^>]*name="category"[^>]*>', html).group(0)
    assert 'type="hidden"' in tag and 'value="coursework"' in tag
    assert 'value="internship"' not in html and 'value="award"' not in html
    assert 'value="project"' not in html
    assert "<title>新增課程學習成果｜" in html


def test_project_form_only_offers_project(tmp_path):
    app = make_app(tmp_path)
    html = login(app).get("/student/portfolio/new?category=project").get_data(as_text=True)
    assert 'value="internship"' not in html


def test_internship_edit_page_has_link_field(tmp_path):
    app = make_app(tmp_path)
    _add_records(app, ("internship", "測試實習甲"))
    with app.app_context():
        pid = Portfolio.query.filter_by(title="測試實習甲").one().id
    html = login(app).get(f"/student/portfolio/{pid}/edit").get_data(as_text=True)
    assert 'name="external_url"' in html


def test_legacy_category_still_listed(tmp_path):
    app = make_app(tmp_path)
    _add_records(app, ("other", "測試舊資料"))
    response = login(app).get("/student/portfolio")
    assert response.status_code == 200
    assert "測試舊資料" in response.get_data(as_text=True)


def test_award_categories_exclude_internship_and_coursework():
    from app.services import award_record_service
    assert "internship" not in award_record_service.AWARD_CATEGORIES
    assert "coursework" not in award_record_service.AWARD_CATEGORIES
    assert "award" in award_record_service.AWARD_CATEGORIES


def test_resume_options_with_internship_do_not_break(tmp_path):
    from app.services import internship_resume
    from app.services.journey_service import build_journey
    app = make_app(tmp_path)
    _add_records(app, ("internship", "測試實習甲"), ("activity", "測試活動乙"))
    with app.app_context():
        for row in Portfolio.query.all():
            row.school_year = 3
        db.session.commit()
        student = User.query.filter_by(username="student_syn").one()
        options = internship_resume.build_options(student, build_journey(student))
        titles = [item["title"] for item in options["experiences"]]
    # 五年地圖把實習放進「活動」欄，履歷選項跟著列出，不會出錯
    assert "測試活動乙" in titles and "測試實習甲" in titles


def test_resume_options_label_internship_and_award_by_real_category(tmp_path):
    from app.services import internship_resume
    from app.services.journey_service import build_journey
    app = make_app(tmp_path)
    _add_records(app, ("internship", "測試實習甲"), ("award", "測試獎狀乙"), ("activity", "測試活動丙"), ("project", "測試專題丁"))
    with app.app_context():
        for row in Portfolio.query.all():
            row.school_year = 3
        db.session.commit()
        student = User.query.filter_by(username="student_syn").one()
        options = internship_resume.build_options(student, build_journey(student))
        kinds = {item["title"]: item["kind"] for item in options["experiences"]}
    # 走查 W3：專題只標「專題」，不寫「專題與作品集」
    assert kinds == {"測試實習甲": "實習", "測試獎狀乙": "獎狀", "測試活動丙": "活動", "測試專題丁": "專題"}


def test_learning_outcome_categories_constant_is_shared(tmp_path):
    from app.services.journey_service import LEARNING_OUTCOME_CATEGORIES
    assert LEARNING_OUTCOME_CATEGORIES == ("internship", "coursework", "works")  # 11-28 加作品集
    app = make_app(tmp_path)
    assert app.jinja_env.globals["LEARNING_OUTCOME_CATEGORIES"] == LEARNING_OUTCOME_CATEGORIES


def test_r6_new_form_uses_category_specific_labels(tmp_path):
    """走查 R6：實習、學習檔案、獎狀的欄位名稱與例子不能寫成活動。"""
    import re
    app = make_app(tmp_path)
    client = login(app)
    expected = {"internship": ("實習單位與職位", "實習時數"),
                "coursework": ("作業或報告名稱", "課程與內容"),
                "award": ("獎項名稱", "頒發單位")}
    for category, labels in expected.items():
        html = client.get(f"/student/portfolio/new?category={category}").get_data(as_text=True)
        # 伺服器端畫出的初始文字（不靠 JavaScript 切換）
        title = re.search(r'<span data-cat-text="title">([^<]*)</span>', html).group(1)
        assert title == labels[0], category
        assert labels[1] in html, category
        assert "資訊週志工" not in html.split("data-cat-texts")[0], category


def _give_admission_year(app):
    from datetime import date
    from app.models import StudentProfile
    from app.services.student_rules import academic_year_of
    with app.app_context():
        student = User.query.filter_by(username="student_syn").one()
        db.session.add(StudentProfile(user_id=student.id, student_no="111534999", class_name="資管科三甲",
                                      admission_year=academic_year_of(date.today()) - 2))
        db.session.commit()


def test_r10_save_returns_to_original_category_list_with_anchor(tmp_path):
    """走查 R10：存檔後回原分類清單並帶錨點；成功訊息只留一則；返回與麵包屑回原分類。"""
    import re
    app = make_app(tmp_path)
    _give_admission_year(app)
    client = login(app)
    response = client.post("/student/portfolio", data={"title": "合成實習單位", "category": "internship", "school_year": "1"})
    with app.app_context():
        pid = Portfolio.query.filter_by(title="合成實習單位").one().id
    location = response.headers["Location"]
    assert "category=internship" in location and location.endswith(f"#record-{pid}")
    page = client.get(location.split("#")[0]).get_data(as_text=True)
    assert page.count("已新增") == 1 and "已新增「合成實習單位」" in page
    assert f'id="record-{pid}"' in page

    response = client.post(f"/student/portfolio/{pid}/edit", data={"title": "合成實習單位", "category": "internship", "school_year": "1"})
    assert "category=internship" in response.headers["Location"]
    assert response.headers["Location"].endswith(f"#record-{pid}")

    edit = client.get(f"/student/portfolio/{pid}/edit").get_data(as_text=True)
    assert re.search(r'href="/student/portfolio\?category=internship">返回企業實習</a>', edit)  # 12-01 和左側選單同名
    assert edit.count('href="/student/portfolio?category=internship"') >= 2  # 返回鈕與麵包屑


def test_r10_activity_still_returns_to_general_list(tmp_path):
    app = make_app(tmp_path)
    _give_admission_year(app)
    client = login(app)
    response = client.post("/student/portfolio", data={"title": "合成活動甲", "category": "activity", "school_year": "1"})
    assert "category=" not in response.headers["Location"]
    assert "#record-" in response.headers["Location"]


def test_targets_batch_autobiography_locked_before_open_grade(tmp_path, monkeypatch):
    """走查 R13：專五以前，批次生成自傳草稿鎖住並寫「專五開放」，不給可點的連結。"""
    from app.services import student_rules
    app = make_app(tmp_path)
    with app.app_context():
        student = User.query.filter_by(username="student_syn").one()
        program = AdmissionProgram(program_code="TEST-R13", admission_year=116, school_name="測試大學",
                                   department_name="資訊管理系", admission_category="測試入學", status="published")
        db.session.add(program)
        db.session.flush()
        db.session.add(StudentTarget(student_id=student.id, rule_version_id=program.id))
        db.session.commit()
    monkeypatch.setattr(student_rules, "grade_of", lambda student, today=None: 3)
    html = login(app).get("/student/targets").get_data(as_text=True)
    assert "批次生成自傳草稿（專五開放）" in html
    assert "/student/autobiography/batch" not in html
