"""延畢生（2026-11-29）：不掛班、標示「延畢」，送審改由科主任、副主任代替導師確認。僅為測試資料。"""
from datetime import date

import pytest

from app import create_app
from app.extensions import db
from app.models import (AdmissionProgram, ClassAdvisor, LearningProfileOutput, Notification, PackageReview,
                        StudentProfile, StudentTarget, User)
from app.services import autobiography_service, deferred_graduation, review_snapshot_service
from app.services.journey_service import academic_year_of

SECRET_BIO = "延畢生的祕密自傳全文QQ"


@pytest.fixture
def app(tmp_path):
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True,
                      "UPLOAD_FOLDER": str(tmp_path / "up")})
    with app.app_context():
        db.create_all()
        people = {}
        for name, role, title in [("chief", "staff", "主任"), ("vice", "staff", "副主任"), ("assist", "staff", "科助"),
                                  ("t1", "teacher", None), ("late", "student", None), ("normal", "student", None)]:
            user = User(username=name, display_name=f"{name}（僅為測試資料）", role=role, job_title=title)
            user.set_password("pw")
            db.session.add(user)
            people[name] = user
        db.session.flush()
        year = academic_year_of(date.today())
        db.session.add_all([
            StudentProfile(user_id=people["late"].id, student_no="110534992", class_name=None,
                           admission_year=year - 5, deferred_graduation=True),
            StudentProfile(user_id=people["normal"].id, student_no="111534888", class_name="五資五忠", admission_year=year - 4),
            ClassAdvisor(teacher_id=people["t1"].id, class_name="五資五忠", school_year=year),
        ])
        program = AdmissionProgram(program_code="D1", admission_year=115, school_name="測試大學",
                                   department_name="資管系", status="published")
        db.session.add(program)
        db.session.flush()
        for name in ("late", "normal"):
            db.session.add(StudentTarget(student_id=people[name].id, rule_version_id=program.id))
            db.session.add(LearningProfileOutput(
                student_id=people[name].id, output_type=autobiography_service.OUTPUT_TYPE, source_snapshot_json={},
                content_json={"program_id": program.id, "version": 1, "provider": "demo",
                              "paragraphs": [{"title": "段一", "text": SECRET_BIO}]}))
        db.session.commit()
        ids = {name: user.id for name, user in people.items()}
        ids["program"] = program.id
    return app, ids


def login(app, name):
    client = app.test_client()
    path = "/login" if name in ("late", "normal") else "/staff/login"
    client.post(path, data={"username": name, "password": "pw"})
    return client


def _send(app_, ids, name):
    with app_.app_context():
        student = db.session.get(User, ids[name])
        program = db.session.get(AdmissionProgram, ids["program"])
        review = review_snapshot_service.request_review(student, program)
        return review.id, review.snapshot_json["taken_at"]


def _recipients(app_):
    with app_.app_context():
        return {n.recipient.username: n for n in Notification.query.all()}


def test_deferred_review_goes_to_chief_and_vice_not_teacher(app):
    app_, ids = app
    _send(app_, ids, "late")
    got = _recipients(app_)
    assert set(got) == {"chief", "vice"}
    assert got["chief"].link == f"/staff/students/{ids['late']}#targets"
    assert "延畢生" in got["chief"].message


def test_normal_student_still_goes_to_class_teacher(app):
    app_, ids = app
    _send(app_, ids, "normal")
    got = _recipients(app_)
    assert set(got) == {"t1"}
    assert got["t1"].link.startswith(f"/teacher/students/{ids['normal']}")


def test_deferred_shown_in_chief_list_and_filter(app):
    app_, ids = app
    client = login(app_, "chief")
    # 12-01 使用者決定：沒指定班級的全年級名單不列延畢生；班級下拉的「延畢生」與搜尋仍找得到
    html = client.get("/staff/students").get_data(as_text=True)
    assert "110534992" not in html and "延畢生（不掛班）" in html
    filtered = client.get("/staff/students?class_name=延畢").get_data(as_text=True)
    assert "110534992" in filtered and "data-deferred" in filtered and "111534888" not in filtered
    searched = client.get("/staff/students?q=110534992").get_data(as_text=True)
    assert "110534992" in searched


def test_chief_confirms_for_deferred_student(app):
    app_, ids = app
    review_id, taken_at = _send(app_, ids, "late")
    client = login(app_, "chief")
    page = client.get(f"/staff/students/{ids['late']}").get_data(as_text=True)
    assert "data-deferred-decision" in page and "data-deferred-note" in page
    response = client.post(f"/staff/students/{ids['late']}/package-reviews/{review_id}",
                           data={"decision": "confirmed", "taken_at": taken_at, "autobiography_viewed": "1"})
    assert response.status_code == 302
    with app_.app_context():
        review = db.session.get(PackageReview, review_id)
        assert review.status == "confirmed" and review.teacher_id == ids["chief"]
        note = Notification.query.filter_by(recipient_id=ids["late"]).one()
        assert note.message.startswith("科主任已確認")


def test_vice_can_ask_for_revision_but_needs_comment(app):
    app_, ids = app
    review_id, taken_at = _send(app_, ids, "late")
    client = login(app_, "vice")
    url = f"/staff/students/{ids['late']}/package-reviews/{review_id}"
    assert "comment_error" in client.post(url, data={"decision": "needs_revision", "taken_at": taken_at}).location
    client.post(url, data={"decision": "needs_revision", "taken_at": taken_at, "comment": "證照補考後請上傳"})
    with app_.app_context():
        assert db.session.get(PackageReview, review_id).status == "needs_revision"


def test_assistant_sees_deferred_but_cannot_decide_or_read_autobiography(app):
    app_, ids = app
    review_id, taken_at = _send(app_, ids, "late")
    client = login(app_, "assist")
    page = client.get(f"/staff/students/{ids['late']}").get_data(as_text=True)
    assert "data-deferred" in page
    assert "data-deferred-decision" not in page and SECRET_BIO not in page
    response = client.post(f"/staff/students/{ids['late']}/package-reviews/{review_id}",
                           data={"decision": "confirmed", "taken_at": taken_at})
    assert response.status_code == 403


def test_chief_cannot_take_over_normal_student_review(app):
    app_, ids = app
    review_id, taken_at = _send(app_, ids, "normal")
    client = login(app_, "chief")
    assert "data-deferred-decision" not in client.get(f"/staff/students/{ids['normal']}").get_data(as_text=True)
    response = client.post(f"/staff/students/{ids['normal']}/package-reviews/{review_id}",
                           data={"decision": "confirmed", "taken_at": taken_at})
    assert response.status_code == 403


def test_deferred_student_put_back_in_class_uses_teacher(app):
    """主任把延畢生放回某個班級：照一般導師流程。"""
    app_, ids = app
    with app_.app_context():
        db.session.get(User, ids["late"]).student_profile.class_name = "五資五忠"
        db.session.commit()
    _send(app_, ids, "late")
    assert set(_recipients(app_)) == {"t1"}


def test_mark_demo_students_marks_six_roster_students():
    from app.services import roster_seed
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True})
    with app.app_context():
        db.create_all()
        roster_seed.seed(today=date(2026, 11, 29))
        year = academic_year_of(date(2026, 11, 29)) - 5
        assert deferred_graduation.mark_demo_students(year) == 6
        db.session.commit()
        rows = StudentProfile.query.filter_by(deferred_graduation=True).all()
        assert len(rows) == 6 and all(p.class_name is None and p.admission_year == year for p in rows)
        assert deferred_graduation.mark_demo_students(year) == 0  # 重跑不重複


def test_migration_adds_and_removes_deferred_column(tmp_path):
    """舊資料庫（student_profiles 沒有 deferred_graduation）升級補欄位、降級拿掉、再升級（只在 SQLite 測）。"""
    from sqlalchemy import inspect
    app = create_app({"SQLALCHEMY_DATABASE_URI": f"sqlite:///{tmp_path / 'old.db'}", "TESTING": True})
    runner = app.test_cli_runner()

    def columns():
        with app.app_context():
            db.engine.dispose()
            return {column["name"] for column in inspect(db.engine).get_columns("student_profiles")}

    with app.app_context():
        db.create_all()
        with db.engine.begin() as connection:
            connection.exec_driver_sql("ALTER TABLE student_profiles DROP COLUMN deferred_graduation")
    assert runner.invoke(args=["db", "stamp", "h20261129a01"]).exit_code == 0
    assert runner.invoke(args=["db", "upgrade"]).exit_code == 0
    assert "deferred_graduation" in columns()
    assert runner.invoke(args=["db", "downgrade", "h20261129a01"]).exit_code == 0
    assert "deferred_graduation" not in columns()
    assert runner.invoke(args=["db", "upgrade"]).exit_code == 0
    assert "deferred_graduation" in columns()
