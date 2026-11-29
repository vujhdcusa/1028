"""準備度：歷年成績單要看修了幾門，不能只看平均（11-29 使用者：準備度排行怎麼全是 100）。

專三學生只有 4 門課、平均 86，原本「歷年成績單」就算滿分，只採計成績單的校系全部 100%。
"""
from app.extensions import db
from app.models import LearningCourseRecord
from app.services.gap_service import analyze_gap
from tests.test_admission_services import app, make_program, make_student  # noqa: F401


def _courses(student, count, score=90, per_year=None):
    for index in range(count):
        year = 1 + (index // per_year if per_year else 0)
        db.session.add(LearningCourseRecord(student_id=student.id, school_year=year, semester="上",
                                            course_name=f"科目{index}", normalized_course_name=f"科目{index}",
                                            score=score))
    db.session.flush()


def test_few_courses_in_third_year_is_not_full_grade_readiness(app):
    student = make_student()  # 113 入學，2026-11 是專三：已修完 4 個學期
    _courses(student, 4)
    program = make_program([("歷年成績", 100, "grades")])
    readiness = analyze_gap(student, program)["readiness"]
    assert readiness < 50, readiness


def test_full_transcript_in_third_year_is_full(app):
    student = make_student()
    _courses(student, 40, per_year=20)  # 4 學期、每學期約 10 門
    program = make_program([("歷年成績", 100, "grades")])
    assert analyze_gap(student, program)["readiness"] == 100


def test_first_year_student_is_not_penalised_for_course_count(app):
    student = make_student(admission_year=115)  # 專一：還沒有修完的學期
    _courses(student, 2)
    program = make_program([("歷年成績", 100, "grades")])
    assert analyze_gap(student, program)["readiness"] == 100


def test_unknown_grade_keeps_average_only(app):
    student = make_student(admission_year=None)
    _courses(student, 2)
    program = make_program([("歷年成績", 100, "grades")])
    assert analyze_gap(student, program)["readiness"] == 100
