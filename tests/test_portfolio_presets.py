"""11-29：新增經歷的常用範本與名稱建議、示範學生每一類準備度至少一筆。資料僅為測試資料。"""
import runpy
from pathlib import Path

from app import create_app
from app.extensions import db
from app.models import Portfolio, User
from tests.test_cloud_storage_routes import login, make_app

ROOT = Path(__file__).resolve().parents[1]


def test_new_record_form_offers_presets_and_name_suggestions(tmp_path):
    app = make_app(tmp_path)
    html = login(app).get("/student/portfolio/new?category=competition").get_data(as_text=True)
    assert "preset-box\" data-presets-box" in html and "常用範本" in html
    assert 'list="record-title-suggestions"' in html
    assert "全國技藝競賽 資訊類" in html  # 競賽的常見名稱
    for key in ("activity", "competition", "service", "leadership", "internship", "coursework", "award"):
        assert f'"{key}"' in html


def test_edit_and_project_forms_have_no_presets(tmp_path):
    app = make_app(tmp_path)
    client = login(app)
    assert "preset-box\" data-presets-box" not in client.get("/student/portfolio/new?category=project").get_data(as_text=True)
    with app.app_context():
        student = User.query.filter_by(username="student_syn").one()
        record = Portfolio(student_id=student.id, category="activity", title="測試活動", status="draft")
        db.session.add(record)
        db.session.commit()
        pid = record.id
    assert "preset-box\" data-presets-box" not in client.get(f"/student/portfolio/{pid}/edit").get_data(as_text=True)


def test_demo_students_have_every_readiness_category():
    """老師 11-27 試用：示範學生準備度有一類是 0。每位示範學生活動、競賽、服務、幹部、專題都要有已確認資料。"""
    seed = runpy.run_path(str(ROOT / "scripts" / "run_demo.py"), run_name="demo_readiness")["seed"]
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite://", "TESTING": True})
    with app.app_context():
        db.create_all()
        seed()
        from app.services.gap_service import student_evidence
        for username in ("113534901", "113534902", "111534903"):
            student = User.query.filter_by(username=username).one()
            evidence = student_evidence(student)
            assert all(count > 0 for count in evidence["totals"].values()), (username, evidence["totals"])
            categories = {r.category for r in Portfolio.query.filter_by(student_id=student.id, status="confirmed")}
            assert "project" in categories, username
