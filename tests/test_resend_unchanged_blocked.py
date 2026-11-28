"""導師退回後，資料與自傳都沒改就不能重送（走查 P-12，2026-11-25）。僅為測試資料。"""
from app.extensions import db
from app.models import AdmissionProgram, AuditLog, PackageReview, StudentTarget, User
from app.services import review_snapshot_service
from tests.test_autobiography import app, login  # noqa: F401


def _returned(app):
    """一個被退回的目標，退回當時的快照就是現在的資料。"""
    with app.app_context():
        stu = User.query.filter_by(username="stu").one()
        program = AdmissionProgram(program_code="RU-1", admission_year=115, school_name="測試學校",
                                   department_name="資訊管理系", admission_category="日間部申請入學",
                                   status="published")
        db.session.add(program)
        db.session.flush()
        db.session.add(StudentTarget(student_id=stu.id, rule_version_id=program.id, preference_rank=1))
        snapshot = review_snapshot_service.build_snapshot(stu, program)
        db.session.add(PackageReview(student_id=stu.id, rule_version_id=program.id, status="needs_revision",
                                     comment="請補專題負責部分（測試用）", snapshot_json=snapshot))
        db.session.commit()
        return stu.id, program.id


def test_unchanged_after_return_is_detected(app):
    stu_id, pid = _returned(app)
    with app.app_context():
        stu, program = db.session.get(User, stu_id), db.session.get(AdmissionProgram, pid)
        assert review_snapshot_service.unchanged_since_revision(stu, program) is True
        review = PackageReview.query.filter_by(student_id=stu_id).one()
        changed = dict(review.snapshot_json)
        changed["facts"] = list(changed.get("facts", [])) + [{"text": "舊快照裡多一筆（測試用）"}]
        review.snapshot_json = changed
        db.session.commit()
        assert review_snapshot_service.unchanged_since_revision(stu, program) is False


def test_pending_or_confirmed_reviews_are_not_blocked(app):
    stu_id, pid = _returned(app)
    with app.app_context():
        review = PackageReview.query.filter_by(student_id=stu_id).one()
        for status in ("pending", "confirmed"):
            review.status = status
            db.session.commit()
            assert review_snapshot_service.unchanged_since_revision(
                db.session.get(User, stu_id), db.session.get(AdmissionProgram, pid)) is False


def test_resend_route_blocks_and_explains(app, monkeypatch):
    stu_id, pid = _returned(app)
    monkeypatch.setattr("app.services.student_rules.review_block_reason", lambda *args, **kwargs: None)
    monkeypatch.setattr("app.services.target_preferences.formal_error", lambda *a, **k: None)
    client = login(app, "stu")
    response = client.post(f"/student/targets/{pid}/review")
    assert response.status_code == 302 and "unchanged=1" in response.location
    with app.app_context():
        assert PackageReview.query.filter_by(student_id=stu_id).count() == 1
        assert AuditLog.query.filter_by(action="package_review.resend_unchanged_blocked").count() == 1
    page = client.get(response.location).get_data(as_text=True)
    assert "data-resend-unchanged" in page
