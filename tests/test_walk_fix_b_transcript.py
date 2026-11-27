"""走查修正 B 批 R4a：成績單依年級學期收合（合成資料）。"""
from app import create_app
from app.extensions import db
from app.models import LearningCourseRecord, StudentProfile, User


def _client(tmp_path):
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True,
                      "UPLOAD_FOLDER": str(tmp_path)})
    with app.app_context():
        db.create_all()
        student = User(username="stu", display_name="合成學生", role="student")
        student.set_password("pw")
        db.session.add(student)
        db.session.flush()
        db.session.add(StudentProfile(user_id=student.id, student_no="SYN0001", admission_year=113))
        for year, sem, name, score in [(1, "1", "甲課", 80), (1, "1", "乙課", 90),
                                       (1, "2", "丙課", 70), (2, "1", "丁課", 60)]:
            db.session.add(LearningCourseRecord(
                student_id=student.id, course_name=name, normalized_course_name=name,
                school_year=year, semester=sem, credits=2, score=score, confirmation_status="confirmed"))
        db.session.commit()
    client = app.test_client()
    client.post("/login", data={"username": "stu", "password": "pw"})
    return client


def test_courses_grouped_in_details_and_only_latest_open(tmp_path):
    html = _client(tmp_path).get("/student/learning-profile").get_data(as_text=True)
    assert html.count('<details class="course-group"') == 3
    assert html.count('<details class="course-group" open') == 1
    latest = html.split('<details class="course-group"', 1)[1]
    assert "open" in latest.split(">", 1)[0]  # 最近一學期排第一並展開
    assert "丁課" in latest.split("</details>", 1)[0]


def test_group_summary_shows_count_and_average(tmp_path):
    html = _client(tmp_path).get("/student/learning-profile").get_data(as_text=True)
    assert "2 門" in html and "平均 85" in html
