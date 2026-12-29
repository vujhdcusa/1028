"""教職員端篩選連動（12-02 使用者錄影：主任選專五，班級還列一年級的班，選下去「共 0 位」）。僅為測試資料。"""
import re
from datetime import date

import pytest

from app import create_app
from app.extensions import db
from app.models import ClassAdvisor, StudentProfile, User
from app.services.journey_service import academic_year_of


@pytest.fixture
def app():
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True})
    with app.app_context():
        db.create_all()
        people = {}
        for name, role, title in [("chief", "staff", "主任"), ("t1", "teacher", None),
                                  ("s1", "student", None), ("s2", "student", None), ("s3", "student", None),
                                  ("s4", "student", None)]:
            user = User(username=name, display_name=name, role=role, job_title=title)
            user.set_password("pw")
            db.session.add(user)
            people[name] = user
        db.session.flush()
        year = academic_year_of(date.today())
        db.session.add_all([
            StudentProfile(user_id=people["s1"].id, student_no="T1", class_name="五資一孝", admission_year=year),      # 專一
            StudentProfile(user_id=people["s2"].id, student_no="T2", class_name="五資五孝", admission_year=year - 4),  # 專五
            StudentProfile(user_id=people["s3"].id, student_no="T3", class_name="五資三孝", admission_year=year - 2),  # 專三
            StudentProfile(user_id=people["s4"].id, student_no="T4", class_name="五資二孝", admission_year=year - 1),  # 專二
            ClassAdvisor(teacher_id=people["t1"].id, class_name="五資三孝", school_year=year),
            ClassAdvisor(teacher_id=people["t1"].id, class_name="五資一孝", school_year=year),
        ])
        db.session.commit()
    return app


def login(app, name):
    client = app.test_client()
    client.post("/staff/login" if name in ("chief", "t1") else "/login", data={"username": name, "password": "pw"})
    return client


def _option_order(html, select_name):
    block = re.search(r'<select name="%s"[^>]*>(.*?)</select>' % select_name, html, re.S).group(1)
    return re.findall(r'<option value="([^"]*)"', block)


def test_students_contradiction_resets_class_with_note(app):
    html = login(app, "chief").get("/staff/students?grade=5&class_name=五資一孝").get_data(as_text=True)
    assert "班級已改回「全部」" in html and "五資一孝" in html and "專五" in html
    assert "共 1 位" in html and "共 0 位" not in html


def test_students_class_options_carry_grade_and_sorted(app):
    html = login(app, "chief").get("/staff/students").get_data(as_text=True)
    assert 'data-cascade-parent="grade"' in html
    assert 'value="五資一孝" data-p-grade="1"' in html and 'value="五資五孝" data-p-grade="5"' in html
    assert _option_order(html, "class_name")[1:5] == ["五資一孝", "五資二孝", "五資三孝", "五資五孝"]


def test_students_consistent_filter_has_no_note(app):
    html = login(app, "chief").get("/staff/students?grade=5&class_name=五資五孝").get_data(as_text=True)
    assert "已改回" not in html and "共 1 位" in html


def test_students_empty_explains_which_condition(app):
    html = login(app, "chief").get("/staff/students?grade=5&q=查無此人").get_data(as_text=True)
    assert "找不到「查無此人」" in html and "清除搜尋" in html


def test_meeting_contradiction_resets_class_and_cohort(app):
    year = academic_year_of(date.today())
    client = login(app, "chief")
    html = client.get("/staff/meeting?grade=5&class_name=五資一孝").get_data(as_text=True)
    assert "班級已改回「全部」" in html
    html = client.get(f"/staff/meeting?grade=5&cohort={year}").get_data(as_text=True)
    assert "入學學年度已改回「全部」" in html
    assert 'data-cascade-parent="grade cohort"' in html
    assert f'value="{year}" data-p-grade="1"' in html
    assert f'data-p-grade="5" data-p-cohort="{year - 4}"' in html


def test_meeting_list_reconciles_too(app):
    html = login(app, "chief").get("/staff/meeting/list?metric=students&grade=5&class_name=五資一孝").get_data(as_text=True)
    assert "班級已改回「全部」" in html


def test_teacher_class_filter_sorted_by_grade(app):
    html = login(app, "t1").get("/teacher/roster").get_data(as_text=True)
    block = re.search(r'<select id="teacher-class-filter"[^>]*>(.*?)</select>', html, re.S).group(1)
    assert re.findall(r'<option value="([^"]*)"', block) == ["", "五資一孝", "五資三孝"]


def test_teacher_roster_pending_zero_explained(app):
    html = login(app, "t1").get("/teacher/roster?class_name=五資三孝&pending=1").get_data(as_text=True)
    # 已有的提示「目前沒有待確認的學生」說明原因；0 位的「待確認」仍保留（目前選的）
    assert "目前沒有待確認的學生" in html and re.search(r'is-current"[^>]*>待確認 <b>0</b>', html)


def test_meeting_class_rows_sorted_by_grade(app):
    from app.services import meeting_stats
    with app.app_context():
        chief = User.query.filter_by(username="chief").first()
        labels = [row["label"] for row in meeting_stats.build(chief)["rows"]]
    assert labels == ["五資一孝", "五資二孝", "五資三孝", "五資五孝"]
