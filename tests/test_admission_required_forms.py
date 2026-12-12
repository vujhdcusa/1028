"""簡章指定表件（2026-12-12）：先讀資料表，沒有資料才用內建的北商表 A、表 B；新增學校只加資料、不改程式。"""
import pytest
from docx import Document

from app import create_app
from app.extensions import db
from app.models import AdmissionProgram, AdmissionRequiredForm, StudentProfile, User
from app.services.admission_required_forms import (
    NTUB_CHAPTER_ORDER, chapter_order_for, import_forms_csv, required_forms,
)
from app.services.admission_service import import_seed_programs
from app.services.package_service import build_package_docx, package_chapters

HEADER = "學校,系所,志願代碼,學年度,表件名稱,附錄編號,簡章頁碼,由誰填寫,必繳或選繳,官方下載網址,備註\n"


@pytest.fixture()
def app():
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True})
    with app.app_context():
        db.create_all()
        import_seed_programs()
        # 僅為測試資料：第二間學校，用來確認「加資料就能多一間」
        db.session.add(AdmissionProgram(program_code="999001", admission_year=116, school_name="測試科技大學",
                                        department_name="資訊管理系", status="published",
                                        source_url="https://example.edu.tw/116.pdf"))
        # 種子資料只有 115 學年的北商；簡章指定表件是 116 學年才有的，所以補一筆 116
        db.session.add(AdmissionProgram(program_code="208003", admission_year=116, school_name="國立臺北商業大學",
                                        department_name="資訊管理系", status="published"))
        db.session.commit()
        yield app


def _ntub():
    return AdmissionProgram.query.filter_by(program_code="208003", admission_year=116).one()


def _other():
    return AdmissionProgram.query.filter_by(program_code="999001").one()


def _write(tmp_path, body):
    path = tmp_path / "forms.csv"
    path.write_text(HEADER + body, encoding="utf-8-sig")
    return path


def test_builtin_ntub_forms_still_work_when_table_is_empty(app):
    forms = required_forms(_ntub())

    assert forms["source"] == "builtin"
    assert [item["label"] for item in forms["items"]] == ["表 A 自我推薦摘要表", "表 B 課程學習成果工作內容與貢獻度表"]
    assert all(item["url"].startswith("https://imd.ntub.edu.tw/") for item in forms["items"])
    assert forms["official_page"] and forms["prospectus"].endswith("#page=77")


def test_program_without_forms_returns_none(app):
    assert required_forms(_other()) is None
    assert chapter_order_for(_other()) is None


def test_table_rows_take_priority_and_keep_the_same_shape(app):
    program = _other()
    program.required_form_rows = [
        AdmissionRequiredForm(label="推薦函", appendix_ref="附錄三", prospectus_page=42, filled_by="recommender",
                              download_url="https://example.edu.tw/rec.docx",
                              official_page_url="https://example.edu.tw/forms", sort_order=1),
        AdmissionRequiredForm(label="經歷總表", appendix_ref="附錄二", prospectus_page=41, is_required=False, sort_order=0),
    ]
    db.session.commit()

    forms = required_forms(_other())

    assert forms["source"] == "table"
    assert [item["label"] for item in forms["items"]] == ["經歷總表", "推薦函"]   # 依排序
    first, second = forms["items"]
    assert first["url"] is None and first["is_required"] is False and first["filled_by_label"] == "學生自己填"
    assert second["appendix"] == "附錄三" and second["page"] == 42 and second["filled_by_label"] == "推薦人填"
    assert forms["official_page"] == "https://example.edu.tw/forms"
    assert forms["prospectus"] == "https://example.edu.tw/116.pdf#page=41"


def test_ntub_chapter_order_does_not_leak_to_other_schools(app):
    program = _other()
    program.required_form_rows = [AdmissionRequiredForm(label="推薦函")]
    db.session.commit()

    assert chapter_order_for(_ntub()) == NTUB_CHAPTER_ORDER
    assert [chapter["code"] for chapter in package_chapters(_ntub())][:2] == ["02", "08"]
    assert package_chapters(_other())[0]["code"] == "resume"   # 別的學校照系統預設順序


def test_import_csv_replaces_old_rows_and_reports_skipped_lines(app, tmp_path):
    path = _write(tmp_path, (
        "測試科技大學,資訊管理系,999001,116,經歷總表,附錄二,41,學生,必繳,https://example.edu.tw/a.docx,\n"
        "測試科技大學,資訊管理系,999001,116,推薦函,附錄三,42,推薦人,選繳,,需親簽\n"
        "不存在大學,資管系,000123,116,切結書,,,學生,必繳,,\n"
        "測試科技大學,資訊管理系,999001,116,,附錄四,43,學生,必繳,,\n"
        "測試科技大學,資訊管理系,999001,116,同意書,附錄五,四十四,學生,必繳,,\n"
        "測試科技大學,資訊管理系,999001,116,審查表,附錄六,45,不知道誰,必繳,,\n"
    ))

    result = import_forms_csv(path)
    again = import_forms_csv(path)   # 重複匯入不會變兩倍

    assert result["imported"] == 2 and result["programs"] == 1 and again["imported"] == 2
    assert len(result["skipped"]) == 4
    assert "沒有志願 000123" in result["skipped"][0] and "表件名稱空白" in result["skipped"][1]
    assert "不是數字" in result["skipped"][2] and "看不懂" in result["skipped"][3]
    rows = AdmissionRequiredForm.query.order_by(AdmissionRequiredForm.sort_order).all()
    assert [(row.label, row.filled_by, row.is_required, row.note) for row in rows] == [
        ("經歷總表", "student", True, None), ("推薦函", "recommender", False, "需親簽")]


def test_package_docx_lists_table_forms_even_without_download_link(app):
    program = _other()
    program.required_form_rows = [
        AdmissionRequiredForm(label="經歷總表", download_url="https://example.edu.tw/a.docx", sort_order=0),
        AdmissionRequiredForm(label="推薦函", sort_order=1),   # 沒有下載網址也不能讓匯出失敗
    ]
    student = User(username="stu", display_name="測試學生", role="student")   # 僅為測試資料
    student.set_password("pw")
    db.session.add(student)
    db.session.flush()
    db.session.add(StudentProfile(user_id=student.id, student_no="111534900", class_name="資管科五甲", admission_year=111))
    db.session.commit()

    text = "\n".join(paragraph.text for paragraph in Document(build_package_docx(student, _other())).paragraphs)

    assert "簡章要求" in text and "推薦函" in text
