"""導師端：待審／已退回／已確認件數、班上誰需要關心預警、名單原頁展開。（僅為測試資料）"""
from datetime import datetime, timedelta, timezone

import pytest

from app.extensions import db
from app.models import (AdmissionProgram, AttendanceSummary, AuditLog, LearningProfileOutput,
                        PackageReview, StudentProfile, StudentTarget, User)
from app.services import graduation_check_service as check
from app.services import teacher_attention
from tests.test_graduation_case_pages import as_user, pages_app

NOW = datetime(2026, 11, 24, 12, 0, tzinfo=timezone.utc)


@pytest.fixture
def app(tmp_path):
    app = pages_app(tmp_path)
    with app.app_context():
        program = AdmissionProgram(program_code="TA-01", admission_year=116, school_name="測試大學",
                                   department_name="資訊管理系", admission_category="測試入學", status="published")
        db.session.add(program)
        db.session.commit()
    return app


def _stu(app):
    return User.query.filter_by(username="stu").one()


def _prog():
    return AdmissionProgram.query.filter_by(program_code="TA-01").one()


def _review(student, status, when, reviewed=None):
    # 送審一定是志願序裡的校系（12-02 夜：移回收藏的送審不算導師待辦）
    if not StudentTarget.query.filter_by(student_id=student.id, rule_version_id=_prog().id).first():
        db.session.add(StudentTarget(student_id=student.id, rule_version_id=_prog().id, preference_rank=1))
    db.session.add(PackageReview(student_id=student.id, rule_version_id=_prog().id, status=status,
                                 requested_at=when, reviewed_at=reviewed))


def _flags(app, **kw):
    with app.app_context():
        rows = teacher_attention.build([_stu(app)], now=NOW, **kw)
        return {f["key"]: f for r in rows for f in r["flags"]}


def test_review_counts_use_latest_review_per_target(app):
    with app.app_context():
        s = _stu(app)
        _review(s, "needs_revision", NOW - timedelta(days=5))
        _review(s, "pending", NOW - timedelta(days=1))  # 這筆才是最新
        db.session.commit()
        counts = teacher_attention.review_counts([s])
    assert counts == {"pending": 1, "returned": 0, "confirmed": 0}


def test_review_counts_returned_and_confirmed(app):
    with app.app_context():
        s = _stu(app)
        _review(s, "needs_revision", NOW - timedelta(days=2))
        db.session.commit()
        assert teacher_attention.review_counts([s])["returned"] == 1


def test_missing_flag_names_missing_categories(app):
    flags = _flags(app)
    assert "missing" in flags
    assert "還沒有" in flags["missing"]["basis"]


def test_absence_flag_uses_term_total_only(app):
    with app.app_context():
        db.session.add(AttendanceSummary(student_id=_stu(app).id, school_year=115, semester=1,
                                         totals={"曠課": 12, "事假": 20, "病假": 5}))
        db.session.commit()
    flag = _flags(app)["absence"]
    assert "37" in flag["basis"] and "115" in flag["basis"]


def test_absence_below_threshold_not_flagged(app):
    with app.app_context():
        db.session.add(AttendanceSummary(student_id=_stu(app).id, school_year=115, semester=1,
                                         totals={"曠課": 2, "病假": 3}))
        db.session.commit()
    assert "absence" not in _flags(app)


def test_inactive_flag_when_last_login_old(app):
    with app.app_context():
        db.session.add(AuditLog(user_id=_stu(app).id, action="student.login",
                                created_at=NOW - timedelta(days=30)))
        db.session.commit()
    flag = _flags(app)["inactive"]
    assert "30" in flag["basis"]


def test_inactive_flag_never_logged_in(app):
    assert "尚未登入" in _flags(app)["inactive"]["basis"]


def test_recent_login_not_flagged(app):
    with app.app_context():
        db.session.add(AuditLog(user_id=_stu(app).id, action="student.login", created_at=NOW - timedelta(days=2)))
        db.session.commit()
    assert "inactive" not in _flags(app)


def test_returned_unchanged_flag(app):
    with app.app_context():
        s = _stu(app)
        _review(s, "needs_revision", NOW - timedelta(days=9), reviewed=NOW - timedelta(days=8))
        db.session.commit()
    flag = _flags(app)["returned_unchanged"]
    assert "8" in flag["basis"]


def test_returned_then_edited_not_flagged(app):
    with app.app_context():
        s = _stu(app)
        _review(s, "needs_revision", NOW - timedelta(days=9), reviewed=NOW - timedelta(days=8))
        db.session.add(LearningProfileOutput(student_id=s.id, output_type="autobiography",
                                             content_json={"program_id": _prog().id, "paragraphs": []},
                                             source_snapshot_json={}, created_at=NOW - timedelta(days=3)))
        db.session.commit()
    assert "returned_unchanged" not in _flags(app)


def test_credit_gap_flag_names_item(app, monkeypatch):
    def fake(student, today=None, curriculum=None):
        return {"stage": {"grade": 5, "formal": True},
                "items": {"required_credits": {"result": "gap", "current_amount": 6, "unit": "學分"}}}
    monkeypatch.setattr(check, "assess", fake)
    flag = _flags(app)["credit"]
    assert "必修學分" in flag["basis"] and "6" in flag["basis"]


def test_dashboard_shows_counts_and_attention_with_basis(app):
    with app.app_context():
        s = _stu(app)
        _review(s, "pending", NOW - timedelta(days=1))
        db.session.commit()
    html = as_user(app, "tea").get("/teacher/dashboard").get_data(as_text=True)
    assert "data-review-counts" in html
    assert "待審" in html and "已退回" in html and "已確認" in html
    assert "班上誰需要關心" in html
    assert "判斷依據" in html


def test_dashboard_attention_scoped_to_own_class(app):
    with app.app_context():
        other = User.query.filter_by(username="other").one()
        db.session.add(StudentProfile(user_id=other.id, student_no="88888", admission_year=111, class_name="別班"))
        db.session.commit()
        other_name = other.display_name
    html = as_user(app, "tea").get("/teacher/dashboard").get_data(as_text=True)
    assert other_name not in html.split("班上誰需要關心")[1]


def test_roster_has_counts_and_inline_expand(app):
    html = as_user(app, "tea").get("/teacher/roster").get_data(as_text=True)
    assert "data-review-counts" in html
    assert "data-row-expand" in html
    assert "teacher-roster-expand.js" in html


def test_attention_never_sent_to_external_ai():
    import inspect
    src = inspect.getsource(teacher_attention)
    assert "ai_gateway" not in src and "gemini" not in src.lower()
