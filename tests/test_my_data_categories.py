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
