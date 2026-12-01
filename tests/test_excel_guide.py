"""Excel 欄位說明頁與 Excel 裡的說明工作表（2026-12-01）。全部是假資料，僅為測試資料。"""
from datetime import date
from io import BytesIO

import openpyxl
import pytest

from app import create_app
from app.extensions import db
from app.models import ClassAdvisor, StudentProfile, User
from app.services import excel_guide
from app.services.journey_service import academic_year_of

YEAR = academic_year_of(date.today())
CLASS_NAME = "測試甲班"


@pytest.fixture
def app(tmp_path):
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True,
                      "WTF_CSRF_ENABLED": False, "UPLOAD_FOLDER": str(tmp_path)})
    with app.app_context():
        db.create_all()
        teacher = User(username="fake-t", display_name="測試導師", role="teacher")
        chief = User(username="fake-chief", display_name="測試主任", role="staff", job_title="主任")
        assist = User(username="fake-assist", display_name="測試科助", role="staff", job_title="科助")
        admin = User(username="fake-admin", display_name="測試管理員", role="admin")
        students = [User(username=f"fake-s{i}", display_name=f"測試學生{i}", role="student") for i in range(7)]
        for user in (teacher, chief, assist, admin, *students):
            user.set_password("fake-test-password")
        db.session.add_all([teacher, chief, assist, admin, *students])
        db.session.flush()
        db.session.add(ClassAdvisor(teacher_id=teacher.id, class_name=CLASS_NAME, school_year=YEAR))
        for i, student in enumerate(students):
            db.session.add(StudentProfile(user_id=student.id, student_no=f"TEST-{i:03d}", class_name=CLASS_NAME,
                                          admission_year=YEAR - 4))
        db.session.commit()
    return app


def client_for(app, username):
    with app.app_context():
        user_id = User.query.filter_by(username=username).one().id
    client = app.test_client()
    with client.session_transaction() as session:
        session["user_id"] = user_id
    return client


def test_teacher_sees_own_excel_columns_and_five_row_preview(app):
    html = client_for(app, "fake-t").get("/excel-guide").get_data(as_text=True)
    assert "導師：班級總覽 Excel" in html and "達成率與預警 Excel" not in html
    for name, _ in excel_guide.TEACHER["sheets"][0]["columns"]:
        assert f"<th scope=\"col\">{name}</th>" in html
    assert "前 5 位學生預覽（共 7 位）" in html
    assert html.count("TEST-0") == 5


def test_chief_sees_meeting_guide_with_roster_preview_and_rules(app):
    html = client_for(app, "fake-chief").get("/excel-guide").get_data(as_text=True)
    assert "達成率與預警 Excel" in html and "導師：班級總覽 Excel" not in html
    assert "預覽：學生名單" in html
    assert "備審＝" in html  # 口徑說明和 Excel 同一份（12-02 走查第 41 項收成 4 行）


def test_assistant_without_student_view_gets_no_roster_preview(app):
    from app.models import SystemSetting
    with app.app_context():
        db.session.add(SystemSetting(key="assistant_perm.student_view", value="0"))
        db.session.commit()
    html = client_for(app, "fake-assist").get("/excel-guide").get_data(as_text=True)
    assert "達成率與預警 Excel" in html
    assert "預覽：學生名單" not in html


def test_admin_sees_both_and_student_is_refused(app):
    html = client_for(app, "fake-admin").get("/excel-guide").get_data(as_text=True)
    assert "導師：班級總覽 Excel" in html and "達成率與預警 Excel" in html
    assert client_for(app, "fake-s0").get("/excel-guide").status_code in (302, 403)


def test_download_menus_link_to_the_guide(app):
    roster = client_for(app, "fake-t").get("/teacher/roster").get_data(as_text=True)
    assert 'href="/excel-guide#teacher" data-excel-guide' in roster
    meeting = client_for(app, "fake-chief").get("/staff/meeting").get_data(as_text=True)
    assert 'href="/excel-guide#meeting" data-excel-guide' in meeting


def test_teacher_excel_has_column_sheet_with_same_text(app):
    response = client_for(app, "fake-t").get("/teacher/class-overview.xlsx")
    book = openpyxl.load_workbook(BytesIO(response.data))
    assert book.sheetnames == ["班級總覽", "統計", "欄位說明"]
    rows = [tuple(r) for r in book["欄位說明"].iter_rows(values_only=True)]
    assert ("自傳狀態", dict(excel_guide.TEACHER["sheets"][0]["columns"])["自傳狀態"]) in rows


def test_meeting_excel_notes_list_columns_and_hide_roster_for_assistant(app):
    chief_book = openpyxl.load_workbook(BytesIO(client_for(app, "fake-chief").get("/staff/meeting/export.xlsx").data))
    chief_notes = "\n".join(str(r[0]) for r in chief_book["口徑說明"].iter_rows(values_only=True) if r[0])
    assert "欄位說明" in chief_notes and "備審完成率(%)" in chief_notes and "預警原因" in chief_notes
    from app.models import SystemSetting
    with app.app_context():
        db.session.add(SystemSetting(key="assistant_perm.student_view", value="0"))
        db.session.commit()
    response = client_for(app, "fake-assist").get("/staff/meeting/export.xlsx")
    notes = "\n".join(str(r[0]) for r in openpyxl.load_workbook(BytesIO(response.data))["口徑說明"].iter_rows(values_only=True) if r[0])
    assert "備審完成率(%)" in notes and "【學生名單" not in notes
