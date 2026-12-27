"""科辦測試共用的小測試站：兩位學生、主任、科助、兩位導師，各一筆學校匯入與自己寫的服務紀錄。（僅為測試資料）

2026-12-27 電子獎狀整個拿掉；這兩個工具原本放在 tests/test_award_certificates.py，被別的測試借用，搬到這裡。
"""
from app import create_app
from app.extensions import db
from app.models import ClassAdvisor, Portfolio, StudentProfile, User


def staff_app(tmp_path):
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True, "UPLOAD_FOLDER": str(tmp_path)})
    with app.app_context():
        db.create_all()
        users = {}
        for username, name, role in [("stu", "王小明", "student"), ("other", "林小美", "student"),
                                     ("staff", "林主任", "staff"), ("assistant", "王科助", "staff"),
                                     ("t1", "陳導師", "teacher"), ("t2", "別班導師", "teacher")]:
            # staff 是主任，assistant 是科助
            title = {"staff": "主任", "assistant": "科助"}.get(username)
            user = User(username=username, display_name=name, role=role, job_title=title)
            user.set_password("pw")
            db.session.add(user)
            users[username] = user
        db.session.flush()
        db.session.add(StudentProfile(user_id=users["stu"].id, student_no="111534995", class_name="資管科三甲", admission_year=111))
        db.session.add(StudentProfile(user_id=users["other"].id, student_no="111534997", class_name="資管科三乙", admission_year=111))
        db.session.add(ClassAdvisor(teacher_id=users["t1"].id, class_name="資管科三甲", school_year=115))
        db.session.add(Portfolio(student_id=users["stu"].id, title="1141學期協助資管科麗山國中社團活動共1次",
                                 category="service", school_year=114, semester=1, source="award_record"))
        db.session.add(Portfolio(student_id=users["stu"].id, title="資訊週志工", category="service"))
        db.session.commit()
    return app


def client_for(app, username):
    client = app.test_client()
    client.post("/login", data={"username": username, "password": "pw"})
    return client
