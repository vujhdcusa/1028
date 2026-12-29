import pytest
"""11-26 使用者：實習履歷專四才給導師看；備審資料專五才可以送導師檢查。僅為測試資料。"""
from datetime import date

from app.extensions import db
from app.models import StudentProfile, User
from app.services.journey_service import academic_year_of
from tests.test_internship_resume_draft import FIELDS, app, login  # noqa: F401


def _grade(app, grade):
    with app.app_context():
        stu = User.query.filter_by(username="stu").one()
        StudentProfile.query.filter_by(user_id=stu.id).one().admission_year = academic_year_of(date.today()) - (grade - 1)
        db.session.commit()
        return stu.id


def test_grade_three_resume_is_hidden_from_teacher(app):
    # 先在專四存一份，再模擬資料被改回專三（例如入學年填錯）：導師也不能看
    student_id = _grade(app, 4)
    login(app, "stu").post("/student/internship-resume", data={**FIELDS, "action": "save"})
    _grade(app, 3)
    # 12-01 使用者：學生端全部開放（專三也能填）；導師仍是專四起才看得到
    assert 'data-resume-form' in login(app, "stu").get("/student/internship-resume").get_data(as_text=True)
    page = login(app, "t1").get(f"/teacher/students/{student_id}/internship-resume").get_data(as_text=True)
    assert "data-resume-share-note" in page and "專四開放給導師查看實習履歷" in page
    assert "測試路1號" not in page


def test_grade_four_resume_is_visible_to_teacher(app):
    student_id = _grade(app, 4)
    login(app, "stu").post("/student/internship-resume", data={**FIELDS, "action": "save"})
    page = login(app, "t1").get(f"/teacher/students/{student_id}/internship-resume").get_data(as_text=True)
    assert "測試路1號" in page and "data-resume-share-note" not in page


def test_review_send_needs_grade_five(app):
    from flask import current_app
    from app.services import student_rules
    with app.app_context():
        assert current_app.config["MIN_REVIEW_GRADE"] == 5
        stu = User.query.filter_by(username="stu").one()
        StudentProfile.query.filter_by(user_id=stu.id).one().admission_year = academic_year_of(date.today()) - 3
        db.session.commit()
        assert "專五" in student_rules.review_block_reason(stu)
        StudentProfile.query.filter_by(user_id=stu.id).one().admission_year = academic_year_of(date.today()) - 4
        db.session.commit()
        assert student_rules.review_block_reason(stu) is None


def _resume_rows(app):
    from app.models import LearningProfileOutput
    from app.services.internship_resume_draft import OUTPUT_TYPE
    with app.app_context():
        stu = User.query.filter_by(username="stu").one()
        return LearningProfileOutput.query.filter_by(student_id=stu.id, output_type=OUTPUT_TYPE).count()


@pytest.mark.usefixtures("resume_closed_from_grade5")  # 12-01 預設改成專五也能存；這裡測專五唯讀的設定
def test_grade_five_resume_is_read_only_but_downloadable(app):
    """11-26 使用者：專五上起不能再把實習履歷傳給導師；導師看專四最後存的那一版。"""
    student_id = _grade(app, 4)
    login(app, "stu").post("/student/internship-resume", data={**FIELDS, "action": "save"})
    before = _resume_rows(app)
    _grade(app, 5)
    client = login(app, "stu")
    page = client.get("/student/internship-resume").get_data(as_text=True)
    assert "data-resume-closed" in page and 'value="save"' not in page and "rz-reset-button" not in page
    assert 'value="download"' in page
    changed = {**FIELDS, "addr_2": "專五改過的地址"}
    assert client.post("/student/internship-resume", data={**changed, "action": "save"}).status_code == 302
    assert client.post("/student/internship-resume/reset").status_code == 302
    download = client.post("/student/internship-resume", data={**changed, "action": "download"})
    assert download.status_code == 200 and "wordprocessingml" in download.mimetype
    assert _resume_rows(app) == before  # 專五沒有存任何新版
    teacher = login(app, "t1").get(f"/teacher/students/{student_id}/internship-resume").get_data(as_text=True)
    assert "測試路1號" in teacher and "專五改過的地址" not in teacher


@pytest.mark.usefixtures("resume_closed_from_grade5")  # 12-01 預設改成專五也能存；這裡測專五唯讀的設定
def test_home_button_says_view_from_grade_five(app):
    _grade(app, 5)
    page = login(app, "stu").get("/student/dashboard").get_data(as_text=True)
    assert "查看我的實習履歷" in page and "產生學校格式的實習履歷" not in page


def test_nav_puts_targets_first(app):
    """11-26 使用者：目標校系排在我的五年前面（11-29 拆出備審資料，排第二）。"""
    page = login(app, "stu").get("/student/dashboard").get_data(as_text=True)
    nav = page.split('id="student-mainnav"', 1)[1].split("</nav>", 1)[0]
    assert nav.index("目標校系") < nav.index("備審資料") < nav.index("我的五年") < nav.index("我的資料") < nav.index("畢業門檻")


def test_preference_ranking_opens_at_every_grade(app):
    """12-02 使用者定案：每個年級都能排志願序（原本專五才開放，專三不能排是錯的）。"""
    from app.services import student_rules
    with app.app_context():
        stu = User.query.filter_by(username="stu").one()
        profile = StudentProfile.query.filter_by(user_id=stu.id).one()
        profile.admission_year = academic_year_of(date.today()) - 3
        db.session.commit()
        assert student_rules.can_rank_preferences(stu) is True
        profile.admission_year = academic_year_of(date.today()) - 4
        db.session.commit()
        assert student_rules.can_rank_preferences(stu) is True
    _grade(app, 4)
    client = login(app, "stu")
    page = client.get("/student/targets").get_data(as_text=True)
    assert "專五上學期再排正式志願順序" not in page
    # 專四也能排：不再回 403（這裡沒有志願，所以是 400 資料不對）
    assert client.post("/student/targets/preferences", data={"move": "up", "move_id": "1"}).status_code == 400


@pytest.mark.usefixtures("resume_closed_from_grade5")  # 12-01 預設改成專五也能存；這裡測專五唯讀的設定
def test_phone_three_steps_keep_download_for_grade_four_and_five(app):
    """W04（11-30）：手機、平板窄版單欄三步；底部那顆下載鈕專四、專五都有，專五仍然沒有存檔鈕。"""
    _grade(app, 4)
    page = login(app, "stu").get("/student/internship-resume").get_data(as_text=True)
    assert "css/resume-phone.css" in page and "js/resume-phone.js" in page
    assert "第 1 步" in page and "第 2 步" in page and "data-phone-pages" in page
    assert 'class="button rz-phone-dl__button" type="submit" name="action" value="download"' in page
    assert "下載 Word（約 5 秒）" in page
    _grade(app, 5)
    page = login(app, "stu").get("/student/internship-resume").get_data(as_text=True)
    assert "data-resume-closed" in page and 'value="save"' not in page
    assert page.count('value="download"') == 2  # 電腦版工具列一顆、窄版底部一顆
