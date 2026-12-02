"""12-02 使用者：「116 尚未公告、目前顯示 115」寫進鈴鐺通知。學生登入時通知一次，不重複；老師不通知。合成假資料。"""
from app import create_app
from app.extensions import db
from app.models import Notification, StudentProfile, User
from app.services import prospectus_notice

PASSWORD = "Garden2026walk"


def make_app():
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True,
                      "WTF_CSRF_ENABLED": False, "TWO_FACTOR_REQUIRED": False,
                      "PROSPECTUS_NOTICE": True})
    with app.app_context():
        db.create_all()
        student = User(username="111534999", display_name="合成學生", role="student")
        teacher = User(username="tea", display_name="合成導師", role="teacher")
        for user in (student, teacher):
            user.set_password(PASSWORD)
            db.session.add(user)
        db.session.flush()
        db.session.add(StudentProfile(user_id=student.id, student_no="111534999", class_name="資五甲"))
        db.session.commit()
    return app


def login(app, username):
    response = app.test_client().post("/login", data={"username": username, "password": PASSWORD})
    assert response.status_code == 302


def test_student_gets_one_notice_on_login():
    app = make_app()
    login(app, "111534999")
    login(app, "111534999")
    login(app, "tea")
    with app.app_context():
        notes = Notification.query.filter_by(notify_key=prospectus_notice.NOTIFY_KEY).all()
        assert len(notes) == 1 and notes[0].recipient.role == "student"
        assert "115 學年度簡章" in notes[0].message and "不是今年的" in notes[0].message
        assert notes[0].link == "/student/targets?track=twotech"
        assert prospectus_notice.old_year_count() > 0
