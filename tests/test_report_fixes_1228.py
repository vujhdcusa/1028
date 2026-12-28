"""2026-12-28 測試報告（資管科系統_測試報告_bug清單，F001–F041）的修正；資料都是假的，僅為測試資料。"""
import csv
import io
import re
from pathlib import Path

import openpyxl
import pytest

from app.extensions import db
from app.models import Portfolio, SourceDocument, StudentProfile, User
from tests.test_student_portfolio import login, portfolio_app

ROOT = Path(__file__).resolve().parents[1]


def read(path):
    return (ROOT / path).read_text(encoding="utf-8")


@pytest.fixture()
def client(tmp_path):
    client = portfolio_app(tmp_path).test_client()
    login(client)
    return client


# F006：內容安全政策限制程式來源
def test_f006_csp_limits_script_sources(client):
    policy = client.get("/login").headers["Content-Security-Policy"]
    script = next(part for part in policy.split(";") if part.strip().startswith("script-src"))
    assert "'self'" in script and "https://apis.google.com" in script and "https://accounts.google.com" in script
    assert "*" not in script and "'unsafe-eval'" not in script


# F023：匯出檔裡學生自己填的字不會被 Excel 當成公式
@pytest.mark.parametrize("text", ["=1+1", "+1", "-1", "@SUM(A1)", "\t=1", "\r=1"])
def test_f023_formula_text_is_neutralised(text):
    from app.services.sheet_safe import safe_cell
    assert safe_cell(text) == "'" + text


def test_f023_normal_values_are_untouched():
    from app.services.sheet_safe import safe_cell
    for value in ("王小明（測試）", "111534199", -5, 3.5, None, "", "a=b", "—"):
        assert safe_cell(value) == value


def test_f023_exports_use_it(tmp_path):
    from app.services import school_directory, teacher_export
    from app.models import School
    app = portfolio_app(tmp_path)
    with app.app_context():
        student = User.query.filter_by(username="student").one()
        student.display_name = "=HYPERLINK(1)"
        db.session.add(School(name="=測試大學", region="北部", latitude=25.0, longitude=121.5))
        db.session.commit()
        book = openpyxl.load_workbook(teacher_export.export_class_overview_xlsx([student]))
        cell = book["班級總覽"]["B2"]
        assert cell.value == "'=HYPERLINK(1)" and cell.data_type == "s"
        assert book["統計"]["B2"].value.startswith("=COUNTA")   # 系統自己的統計公式照舊
        text = school_directory.export_schools()
        rows = list(csv.reader(io.StringIO(text.lstrip("\ufeff"))))
        assert rows[1][0] == "'=測試大學"
        # 匯出再匯入是同一所，不會多一所
        assert school_directory.import_schools(text) == (0, 1)


# F027：修改經歷存好要有訊息
def test_f027_edit_shows_saved_message(client):
    client.post("/student/portfolio", data={"title": "測試作品", "category": "activity", "description": "說明"})
    with client.application.app_context():
        pid = Portfolio.query.one().id
    page = client.post(f"/student/portfolio/{pid}/edit", follow_redirects=True,
                       data={"title": "測試作品改", "category": "activity", "description": "說明"}).get_data(as_text=True)
    assert "已儲存「測試作品改」" in page


# F030：往下捲時手邊也有「儲存草稿」；欄位格式不對時頁面上有說明
def test_f030_floating_save_button():
    page = read("app/templates/student_internship_resume.html")
    block = page.split('class="rz-history-float', 1)[1].split("</div>", 1)[0]
    assert 'value="save"' in block and "儲存草稿" in block and "{% if not closed %}" in block
    assert '"invalid"' in read("app/static/js/student-resume-guard.js")


# F033：網址的年級不存在時要說
@pytest.mark.parametrize("grade", ["-5", "99", "abc", "0"])
def test_f033_unknown_grade_is_explained(client, grade):
    page = client.get(f"/student/my-data?grade={grade}").get_data(as_text=True)
    assert "沒有這個年級" in page


def test_f033_normal_page_has_no_notice(client):
    assert "沒有這個年級" not in client.get("/student/my-data").get_data(as_text=True)
    assert "沒有這個年級" not in client.get("/student/my-data?grade=").get_data(as_text=True)


# F034：空檔、假的 PDF 直接擋下，不提供「用原圖」
@pytest.mark.parametrize("content", [b"", b"MZ not a pdf"])
def test_f034_bad_pdf_is_fatal(client, content):
    response = client.post("/upload/pdf-pages", data={"file": (io.BytesIO(content), "a.pdf")})
    assert response.status_code == 400 and response.get_json()["fatal"] is True


def test_f034_damaged_pdf_can_still_be_uploaded(client):
    response = client.post("/upload/pdf-pages", data={"file": (io.BytesIO(b"%PDF-1.4 broken"), "a.pdf")})
    assert response.status_code == 400 and not response.get_json().get("fatal")


# F036：之前辨識失敗的同一份檔再傳，要提醒
def test_f036_failed_file_is_recognised(tmp_path):
    from app.routes.student import _same_file_failed
    app = portfolio_app(tmp_path)
    with app.app_context():
        user = User.query.filter_by(username="student").one()
        db.session.add(SourceDocument(owner_id=user.id, document_type="transcript", display_name="a.pdf",
                                      file_path="x", sha256="a" * 64, status="analysis_failed"))
        db.session.commit()
        assert _same_file_failed(user, "transcript", "a" * 64)
        assert not _same_file_failed(user, "credential", "a" * 64)
        assert not _same_file_failed(user, "transcript", "b" * 64)


# F022：學生名單共用的規則一次名單只讀一次，查詢數不隨人數倍增
def test_f022_list_reads_shared_rules_once(tmp_path):
    from sqlalchemy import event
    from app.services import chief_student_view
    app = portfolio_app(tmp_path)
    with app.app_context():
        for i in range(12):
            user = User(username=f"t{i}", display_name=f"測試{i}", role="student")
            user.set_password("pw")
            db.session.add(user)
            db.session.flush()
            db.session.add(StudentProfile(user_id=user.id, student_no=f"1115300{i:02d}", admission_year=113))
        db.session.commit()
        db.session.expire_all()
        seen = []
        event.listen(db.engine, "before_cursor_execute", lambda c, cu, sql, *rest: seen.append(sql))
        rows = chief_student_view.summaries()
        assert len(rows) == 13
        assert sum("FROM system_settings" in sql for sql in seen) <= 4
        assert sum("FROM curriculum_versions" in sql for sql in seen) <= 2
        assert sum("FROM student_profiles" in sql for sql in seen) <= 1


# F002：登入頁收合的帳密欄位不留在可填、可聚焦的狀態
def test_f002_collapsed_login_fields_are_disabled_by_script():
    page = read("app/templates/partials/login_parts.html")
    assert "auth__fallback" in page and ".disabled = !" in page


# F026：淺色首頁清單分類小字和墨色混過，對比足夠
def test_f026_desk_list_kind_is_darkened():
    css = read("app/static/css/student-v2/home-desk.css")
    rule = re.search(r"\.desk-list__kind \{([^}]*)\}", css).group(1)
    assert "color-mix" in rule


# F031：補的科目填了成績卻沒填名稱、或學分是負數，要擋下並說明，不可默默略過
@pytest.mark.parametrize("name,credits,message", [("", "2", "沒有填科目名稱"), ("網頁設計", "-5", "學分")])
def test_f031_bad_added_row_is_rejected(tmp_path, name, credits, message):
    from app.models import DocumentExtraction, LearningCourseRecord
    from tests.test_learning_profile_confirmation import learning_profile_app, login as login_profile
    app, document_id = learning_profile_app(tmp_path)
    with app.app_context():
        DocumentExtraction.query.one().result_json = {"courses": []}
        db.session.commit()
    client = app.test_client()
    login_profile(client)
    response = client.post(f"/student/learning-profile/documents/{document_id}/review/confirm", follow_redirects=True, data={
        "course_input_mode": "fields", "added_course_name": [name], "added_credits": [credits], "added_score": ["88"],
        "added_semester": ["下"], "added_grade_level": ["一年級"], "courses_json": "[]", "credentials_json": "[]"})
    assert message in response.get_data(as_text=True)
    with app.app_context():
        assert LearningCourseRecord.query.count() == 0


# F030 複驗時發現：電話欄的 pattern 在新版瀏覽器（v 模式）括號沒跳脫就整條失效，等於沒檢查
def test_f030_phone_pattern_escapes_brackets():
    assert r'pattern="[0-9+\-\(\) #]{6,30}"' in read("app/templates/student_internship_resume.html")
