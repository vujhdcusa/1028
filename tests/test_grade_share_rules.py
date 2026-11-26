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
    assert 'data-resume-form' not in login(app, "stu").get("/student/internship-resume").get_data(as_text=True)  # 學生端專四才開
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
