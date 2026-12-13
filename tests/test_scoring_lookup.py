"""查各校配分、整所核准（2026-12-14）。校系是假的，僅為測試資料。"""
import pytest

from app import create_app
from app.extensions import db
from app.models import AdmissionProgram, AdmissionRequirementItem, User

NOTE = {"kind": "total", "text": "總成績：筆試 10%、書面審查 90%", "page": "第11頁", "pending": True,
        "parts": [{"name": "筆試", "share": "10%"}, {"name": "書面審查", "share": "90%"}]}


@pytest.fixture
def app():
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True, "WTF_CSRF_ENABLED": False,
                      "ADMIN_TWO_FACTOR_REQUIRED": False})
    with app.app_context():
        db.create_all()
        for name, role in (("look-s", "student"), ("look-t", "teacher"), ("look-a", "admin")):
            user = User(username=name, display_name="測試使用者", role=role)
            user.set_password("fake-test-password")
            db.session.add(user)
        for code, dept, items in (("UT-1", "應用外語系", True), ("UT-2", "法律系", False)):
            program = AdmissionProgram(program_code=code, admission_year=115, school_name="測試大學", department_name=dept,
                                       admission_category="插大（轉學考）", status="candidate", data_origin="agent",
                                       source_url="https://example.edu.tw/a.pdf", highlights=[dict(NOTE)])
            if items:
                program.items = [AdmissionRequirementItem(source_item_name="自傳", weight_percent=100,
                                                          mapped_categories="autobiography", mapping_status="pending")]
            db.session.add(program)
        db.session.commit()
        yield app
        db.session.remove()
        db.drop_all()


def login(app, name):
    client = app.test_client()
    with client.session_transaction() as session:
        session["user_id"] = User.query.filter_by(username=name).first().id
    return client


def test_exam_shares_appear_for_teacher_and_student_only_after_approval(app):
    from app.services.admission_forms_agent import channel_of
    teacher, admin = login(app, "look-t"), login(app, "look-a")
    assert "測試大學" not in teacher.get("/admission-scoring?q=應用").get_data(as_text=True)
    channel = channel_of(AdmissionProgram.query.first())
    shown = admin.get(f"/admin/programs?year=115&channel={channel}&q=應用外語").get_data(as_text=True)
    assert "測試大學還有 2 個候選校系" in shown        # 數的是整所，不是只有搜到的那一系
    done = admin.post("/admin/programs/approve-school", data={"school": "測試大學", "year": 115, "channel": channel})
    assert done.status_code == 302 and AdmissionProgram.query.filter_by(status="published").count() == 2

    page = teacher.get("/admission-scoring?q=測試 法律").get_data(as_text=True)
    assert "筆試 <b>10%</b>" in page and "法律系" in page and "應用外語系" not in page      # 沒有書審細項的系也查得到
    student = login(app, "look-s").get("/student/targets?track=transfer").get_data(as_text=True)
    assert student.count("data-total-scoring") == 2 and "書面審查看哪些" in student


def test_students_use_the_target_page_instead(app):
    assert login(app, "look-s").get("/admission-scoring").status_code in (302, 403)
