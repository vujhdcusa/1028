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
    # 簡章紙本印的是第 69 頁，PDF 檔是第 77 頁；兩個都要寫，學生翻紙本才找得到
    assert all(item["page_label"] == "第 69 頁（PDF 檔第 77 頁）" for item in forms["items"])


def test_ntub_day_application_115_uses_the_same_forms_but_not_the_skill_review_order(app):
    """北商資管 115 日間部申請入學的簡章也指定表 A、表 B；章節順序是技優甄審的，不套用到這個管道。"""
    program = AdmissionProgram(program_code="DAY-NTUB-11507", admission_year=115, school_name="國立臺北商業大學",
                               department_name="資訊管理系（臺北）", status="published")
    db.session.add(program)
    db.session.commit()

    forms = required_forms(program)

    assert [item["label"] for item in forms["items"]] == ["表 A 自我推薦摘要表", "表 B 課程學習成果工作內容與貢獻度表"]
    assert all(item["page_label"] == "第 25 頁（PDF 檔第 34 頁）" for item in forms["items"])
    assert forms["prospectus"].startswith("https://admis.ntub.edu.tw/")
    assert chapter_order_for(program) is None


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

    package = Document(build_package_docx(student, _other()))
    text = "\n".join(paragraph.text for paragraph in package.paragraphs)
    table = next(t for t in package.tables if t.rows[0].cells[0].text == "表件名稱")

    assert "簡章要求" in text
    assert [cell.text for cell in table.rows[0].cells] == ["表件名稱", "附錄編號", "簡章頁碼", "由誰填寫", "必繳／選繳"]
    assert [row.cells[0].text for row in table.rows[1:]] == ["經歷總表", "推薦函"]


# ---------- 匯出依各校規格組裝、空白章節處理（2026-12-12 指導老師） ----------

from datetime import date
import io
import zipfile

from app.models import AdmissionRequirementItem, CredentialRecord
from app.services import package_zip

DOCX_BYTES = b"PK\x03\x04" + b"0" * 20   # 僅為測試資料：長得像 Word 檔開頭的假內容


def _student(username="stu2"):
    student = User(username=username, display_name="測試學生", role="student")   # 僅為測試資料
    student.set_password("pw")
    db.session.add(student)
    db.session.flush()
    db.session.add(StudentProfile(user_id=student.id, student_no="111534901", class_name="資管科五甲", admission_year=111))
    return student


def _weighted_program():
    """只有證照、競賽有配分的學校：其餘章節（自傳、讀書計畫、專題、社團）是選放。"""
    program = _other()
    for order, (name, weight, keys) in enumerate([("證照", 60, "credential"), ("競賽成果", 40, "competition")]):
        program.items.append(AdmissionRequirementItem(source_item_name=name, weight_percent=weight,
                                                      mapped_categories=keys, mapping_status="confirmed", sort_order=order))
    return program


def _headings(stream):
    return [p.text for p in Document(stream).paragraphs if p.style.name == "Heading 1"]


def test_word_form_table_shows_appendix_page_and_who_fills(app):
    program = _other()
    program.required_form_rows = [AdmissionRequiredForm(label="推薦函", appendix_ref="附錄三", prospectus_page=42,
                                                        filled_by="recommender", is_required=False, note="需親簽")]
    student = _student()
    db.session.commit()

    package = Document(build_package_docx(student, program))
    table = next(t for t in package.tables if t.rows[0].cells[0].text == "表件名稱")

    assert [cell.text for cell in table.rows[1].cells] == ["推薦函\n需親簽", "附錄三", "PDF 檔第 42 頁", "推薦人填", "選繳"]
    assert any("測試科技大學簡章指定的表件" in p.text for p in package.paragraphs)


def test_optional_chapter_without_data_is_not_printed(app):
    program = _weighted_program()
    student = _student()
    db.session.add(CredentialRecord(student_id=student.id, credential_name="網頁設計乙級", level="乙級",
                                    issue_date=date(2025, 11, 2)))
    db.session.commit()

    stream = build_package_docx(student, program)
    titles = [line[3:] for line in _headings(stream)]
    stream.seek(0)
    text = "\n".join(p.text for p in Document(stream).paragraphs)

    assert "證照證明" in titles and "競賽成果" in titles          # 有配分的章節一定留著
    assert not any("自傳" in t or "讀書計畫" in t or "社團" in t for t in titles)   # 選放又沒資料：整章不印
    assert [line[:2] for line in _headings(io.BytesIO(stream.getvalue()))] == [f"{n:02d}" for n in range(1, len(titles) + 1)]
    assert "測試科技大學簡章要求這一項，占 40%" in text        # 競賽有配分但沒資料：留著並註明
    assert "簡章要求這一項，占 60%" not in text               # 證照有資料：不加註


def test_optional_chapter_with_data_is_still_printed(app):
    from app.models import Portfolio
    program = _weighted_program()
    student = _student()
    db.session.add(Portfolio(student_id=student.id, title="班級學藝股長", category="leadership", school_year=2, status="confirmed"))
    db.session.commit()

    titles = [line[3:] for line in _headings(build_package_docx(student, program))]

    assert any("社團" in t and "（選放）" in t for t in titles)


def test_zip_includes_school_blank_forms_from_official_site(app):
    program = _other()
    program.required_form_rows = [
        AdmissionRequiredForm(label="經歷總表", download_url="https://www.example.edu.tw/a", sort_order=0),
        AdmissionRequiredForm(label="推薦函", sort_order=1),                                            # 沒網址
        AdmissionRequiredForm(label="切結書", download_url="https://evil.example.com/x.docx", sort_order=2),   # 不是官方網站
        AdmissionRequiredForm(label="同意書", download_url="https://www.example.edu.tw/broken", sort_order=3),  # 連不上
        AdmissionRequiredForm(label="審查表", download_url="https://www.example.edu.tw/html", sort_order=4),    # 回傳網頁
    ]
    student = _student()
    db.session.commit()
    asked = []

    def fake_fetch(url):
        asked.append(url)
        if url.endswith("broken"):
            raise OSError("連不上")
        return (b"<html>", "text/html") if url.endswith("html") else (DOCX_BYTES, "application/octet-stream")

    data, manifest = package_zip.build_zip(student, program, fetch=fake_fetch)
    names = zipfile.ZipFile(io.BytesIO(data.getvalue())).namelist()

    assert [n.split("/", 1)[1] for n in names if "05_學校指定表件" in n] == ["05_學校指定表件/01_經歷總表.docx"]
    assert not any("evil.example.com" in url for url in asked)      # 非官方網站不連線
    skipped = "\n".join(manifest["skipped"])
    assert "推薦函：學校沒有提供下載網址" in skipped and "切結書：下載網址不是學校或政府網站" in skipped
    assert "同意書：暫時下載不到" in skipped and "審查表：下載到的不是文件檔" in skipped


def test_zip_without_required_forms_never_downloads(app):
    student = _student()
    db.session.commit()

    def boom(url):
        raise AssertionError("沒有指定表件不應該連線")

    data, _ = package_zip.build_zip(student, _other(), fetch=boom)

    assert not any("學校指定表件" in n for n in zipfile.ZipFile(io.BytesIO(data.getvalue())).namelist())


def test_student_page_shows_forms_table_for_any_school(app):
    """12-12：指定表件原本只在北商的準備建議裡出現；別的學校有資料就要看得到。"""
    from app.models import StudentTarget
    program = _other()
    program.required_form_rows = [AdmissionRequiredForm(label="推薦函", appendix_ref="附錄三", prospectus_page=42,
                                                        filled_by="recommender", is_required=False)]
    student = _student("stu3")
    db.session.add(StudentTarget(student_id=student.id, rule_version_id=program.id))
    db.session.commit()
    client = app.test_client()
    client.post("/login", data={"username": "stu3", "password": "pw"})

    html = client.get(f"/student/targets/{program.id}").get_data(as_text=True)

    assert html.count('id="required-admission-forms"') == 1
    assert "簡章指定表件" in html and "推薦函" in html and "附錄三" in html
    assert "PDF 檔第 42 頁" in html and "推薦人填" in html and "選繳" in html


def test_agent_rows_without_url_keep_the_builtin_ntub_downloads(app):
    """12-13 開發機實測：核准 Agent 擷取的北商表件（簡章沒印網址）後，壓縮檔的學校表件不能消失。"""
    builtin = required_forms(_ntub())["items"]
    program = _ntub()
    for label in ("自我推薦摘要表", "課程學習成果工作內容與貢獻度表", "另一張新表"):
        program.required_form_rows.append(AdmissionRequiredForm(label=label, prospectus_page=77, data_origin="agent"))
    db.session.commit()

    forms = required_forms(_ntub())

    assert forms["source"] == "table"
    assert [item["url"] for item in forms["items"]] == [builtin[0]["url"], builtin[1]["url"], None]
    assert [item["appendix"] for item in forms["items"]] == ["表 A", "表 B", ""]
    assert forms["official_page"]


def test_other_school_with_same_form_name_does_not_get_ntub_file(app):
    program = _other()
    program.required_form_rows.append(AdmissionRequiredForm(label="自我推薦摘要表"))
    db.session.commit()

    assert required_forms(_other())["items"][0]["url"] is None
