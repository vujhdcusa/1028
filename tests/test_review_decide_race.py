"""兩位導師同時決定同一份送審時，只有第一個生效（11-24 競態修正，11-27 從 ai-wt-story 移植）。（僅為測試資料）"""
import pytest

from app import create_app
from app.extensions import db
from app.models import AdmissionProgram, AuditLog, Notification, PackageReview, User
from app.services import review_snapshot_service
from app.services.admission_service import import_seed_programs


def test_only_first_decision_from_two_database_sessions(tmp_path):
    test_app = create_app({"SQLALCHEMY_DATABASE_URI": f"sqlite:///{tmp_path / 'review.db'}", "TESTING": True,
                           "UPLOAD_FOLDER": str(tmp_path)})
    taken_at = "2026-11-24T01:00:00+00:00"
    with test_app.app_context():
        db.create_all()
        student = User(username="student", role="student", display_name="合成學生")
        first = User(username="first", role="teacher", display_name="合成導師一")
        second = User(username="second", role="teacher", display_name="合成導師二")
        for user in (student, first, second):
            user.set_password("test-password")
        import_seed_programs()
        program = AdmissionProgram.query.filter_by(program_code="208003").one()
        review = PackageReview(student=student, program=program, status="pending", snapshot_json={"taken_at": taken_at})
        db.session.add_all([review, first, second])
        db.session.commit()
        review_id, student_id, first_id, second_id = review.id, student.id, first.id, second.id

    with test_app.app_context():
        stale = db.session.get(PackageReview, review_id)  # 第二位導師先打開頁面
        second = db.session.get(User, second_id)
        with test_app.app_context():  # 第一位導師用另一個連線先送出
            current = db.session.get(PackageReview, review_id)
            review_snapshot_service.decide(current, db.session.get(User, first_id), "needs_revision", "第一位", taken_at)
        assert stale.status == "pending"
        with pytest.raises(review_snapshot_service.ReviewChanged) as exc:
            review_snapshot_service.decide(stale, second, "needs_revision", "第二位", taken_at)
        assert exc.value.code == "done"

    with test_app.app_context():
        saved = db.session.get(PackageReview, review_id)
        assert (saved.status, saved.teacher_id, saved.comment) == ("needs_revision", first_id, "第一位")
        assert AuditLog.query.filter_by(target_type="package_review", target_id=review_id).count() == 1
        assert Notification.query.filter_by(recipient_id=student_id).count() == 1
