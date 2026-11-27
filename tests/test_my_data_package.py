"""「我的資料」改版：備審 ZIP 的連結清單、導師看得到實習。資料僅為測試資料。"""
import io
from datetime import datetime
import zipfile
from datetime import date

from app.extensions import db
from app.models import (AdmissionProgram, ClassAdvisor, Portfolio, PortfolioEvidence, StudentProfile, User)
from app.services import package_zip
from tests.test_package_send import _stu, app  # noqa: F401  同一組合成資料與夾具

LINK = "https://drive.google.com/file/d/TESTID123/view"


def _build(app_):
    with app_.app_context():
        program = AdmissionProgram.query.filter_by(program_code="Z").one()
        data, _ = package_zip.build_zip(_stu(), program)
    return zipfile.ZipFile(io.BytesIO(data.getvalue()))


def test_zip_has_link_list(app):
    with app.app_context():
        record = Portfolio(student_id=_stu().id, title="測試實習（僅為測試資料）", category="internship",
                           status="confirmed")
        db.session.add(record)
        db.session.flush()
        db.session.add(PortfolioEvidence(portfolio_id=record.id, evidence_type="link", display_name="實習成果簡報",
                                         external_url=LINK))
        db.session.commit()
    archive = _build(app)
    name = next(n for n in archive.namelist() if n.endswith("/連結清單.txt"))
    text = archive.read(name).decode("utf-8")
    assert LINK in text
    assert "測試實習（僅為測試資料）｜實習成果簡報｜" + LINK in text


def test_zip_without_links_has_no_list(app):
    archive = _build(app)
    assert not any(n.endswith("連結清單.txt") for n in archive.namelist())


def test_teacher_sees_internship(app):
    with app.app_context():
        teacher = User(username="tea", display_name="測試導師", role="teacher")
        teacher.set_password("pw-123456789")
        db.session.add(teacher)
        db.session.flush()
        db.session.add(ClassAdvisor(teacher_id=teacher.id, class_name="資管科五甲", school_year=115))
        student = _stu()
        db.session.add(Portfolio(student_id=student.id, title="測試實習甲（僅為測試資料）", category="internship",
                                 status="confirmed"))
        db.session.commit()
        student_id = student.id
    client = app.test_client()
    client.post("/login", data={"username": "tea", "password": "pw-123456789"})
    response = client.get(f"/teacher/students/{student_id}")
    assert response.status_code == 200
    assert "測試實習甲（僅為測試資料）" in response.get_data(as_text=True)


def test_demo_students_have_internship_and_coursework_samples():
    import runpy
    from pathlib import Path
    from app import create_app
    root = Path(__file__).resolve().parents[1]
    seed = runpy.run_path(str(root / "scripts" / "run_demo.py"), run_name="demo_my_data")["seed"]
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite://", "TESTING": True})
    with app.app_context():
        db.create_all()
        seed()
        for username in ("113534901", "113534902", "111534903"):
            student = User.query.filter_by(username=username).one()
            for category in ("internship", "coursework"):
                rows = Portfolio.query.filter_by(student_id=student.id, category=category).all()
                assert len(rows) == 1 and "（僅為測試資料）" in rows[0].title


def _link_record(title, category="internship", **fields):
    record = Portfolio(student_id=_stu().id, title=title, category=category, **{"status": "confirmed", **fields})
    db.session.add(record)
    db.session.flush()
    db.session.add(PortfolioEvidence(portfolio_id=record.id, evidence_type="link", display_name="連結",
                                     external_url=f"https://drive.google.com/file/d/{abs(hash(title)) % 99999}/view"))
    return record


def test_link_list_keeps_one_line_per_link(app):
    with app.app_context():
        _link_record("換行\n標題｜含分隔  與空白")
        db.session.commit()
    archive = _build(app)
    name = next(n for n in archive.namelist() if n.endswith("/連結清單.txt"))
    lines = archive.read(name).decode("utf-8").splitlines()
    assert len(lines) == 1
    assert lines[0].startswith("換行 標題/含分隔 與空白｜連結｜https://")


def test_link_list_leaves_out_excluded_unconfirmed_and_deleted(app):
    with app.app_context():
        _link_record("放進去的實習")
        _link_record("排除的實習", excluded_from_package=True)
        _link_record("草稿的實習", status="draft")
        _link_record("刪掉的實習", deleted_at=datetime(2026, 11, 1))
        db.session.commit()
    archive = _build(app)
    name = next(n for n in archive.namelist() if n.endswith("/連結清單.txt"))
    text = archive.read(name).decode("utf-8")
    assert "放進去的實習" in text
    for hidden in ("排除的實習", "草稿的實習", "刪掉的實習"):
        assert hidden not in text
