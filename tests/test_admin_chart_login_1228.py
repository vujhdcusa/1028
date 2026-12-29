"""管理員首頁「近 14 天登入」折線：學生登入與教職員登入都要算（12-28 修；資料僅為合成資料，不連線）。"""
from app import create_app
from app.extensions import db
from app.models import AuditLog, User
from app.routes.main import _admin_chart


def test_login_line_counts_students_and_staff():
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True, "WTF_CSRF_ENABLED": False})
    with app.app_context():
        db.create_all()
        student = User(username="chart-student", display_name="合成學生（僅為測試資料）", role="student")
        teacher = User(username="chart-teacher", display_name="合成導師（僅為測試資料）", role="teacher")
        for user in (student, teacher):
            user.set_password("pw")
            db.session.add(user)
        db.session.flush()
        db.session.add_all([AuditLog(user_id=student.id, action="student.login") for _ in range(3)])
        db.session.add(AuditLog(user_id=teacher.id, action="user.login"))
        db.session.add(AuditLog(user_id=teacher.id, action="user.login_failed"))  # 失敗的不算
        db.session.commit()
        chart = _admin_chart()
        assert chart["login_total"] == 4
        assert chart["login_week"] == 4
