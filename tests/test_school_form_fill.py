"""把學生資料帶進學校指定的原始表格（2026-12-12 指導老師：備審輸出要照各校簡章附錄的格式）。

測試用的「表 A」是照北商原始表格的欄位文字自己做的假檔案（僅為測試資料），不是學校的檔案。
"""
import io
import re
import zipfile
from datetime import date

import pytest
from docx import Document

from app import create_app
from app.extensions import db
from app.models import (AdmissionProgram, AdmissionRequiredForm, CredentialRecord, LearningCourseRecord, Portfolio,
                        StudentProfile, User)
from app.services import package_zip, school_form_fill

FORM_A_LINES = [
    ["一、基本資料", "申請者姓名：          ", "就讀學校：            ；科別：          "],
    ["二、個人特質 <限100字以內>", ""],
    ["三、修課紀錄 <請列出最重要1～3項>", "1.        ", "2.        ", "3.        "],
    ["四、課程學習成果 <請列出最重要1～2項>",
     "1.專題/作業/作品集名稱：          ", "□個人完成  □小組完成", "重要成果簡述：          ", "參與競賽表現：     (無者免填)     ",
     "2.專題/作業/作品集名稱：          ", "□個人完成  □小組完成", "重要成果簡述：          ", "參與競賽表現：     (無者免填)     "],
    ["五、多元表現 <請列出最重要1～3項具體成果>", "1.        ", "2.        ", "3.        "],
    ["六、其他重要具體成果補充說明 <限100字以內>", "        (無則可免填)        "],
]


def _form_a(lines=FORM_A_LINES):
    document = Document()
    document.add_paragraph("測試大學 資訊管理系（僅為測試資料）")
    document.add_paragraph("自我推薦摘要表")
    table = document.add_table(rows=len(lines), cols=1)
    for row, texts in zip(table.rows, lines):
        cell = row.cells[0]
        cell.paragraphs[0].add_run(texts[0])
        for text in texts[1:]:
            paragraph = cell.add_paragraph()
            for part in re.split(r"( {5,}(?:\([^)]*\) {5,})?)", text):   # 學校原檔的空格是畫底線的空白
                if part:
                    paragraph.add_run(part).underline = True if part.startswith("     ") else None
    document.add_paragraph("申請者親筆簽名：____________      日期：___年___月___日")
    stream = io.BytesIO()
    document.save(stream)
    return stream.getvalue()


def _cells(content):
    table = Document(io.BytesIO(content)).tables[0]
    return [[p.text for p in row.cells[0].paragraphs] for row in table.rows]


@pytest.fixture()
def app():
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True})
    with app.app_context():
        db.create_all()
        student = User(username="stu", display_name="測試學生", role="student")   # 以下皆僅為測試資料
        student.set_password("pw")
        program = AdmissionProgram(program_code="999001", admission_year=116, school_name="測試大學",
                                   department_name="資訊管理系", status="published")
        program.required_form_rows = [AdmissionRequiredForm(label="表 A 自我推薦摘要表",
                                                            download_url="https://www.example.edu.tw/a")]
        db.session.add_all([student, program])
        db.session.flush()
        db.session.add(StudentProfile(user_id=student.id, student_no="111534900", class_name="資管科五甲", admission_year=111))
        for name, score, year in (("體育", 99, 1), ("程式設計", 90, 2), ("資料庫管理", 92, 3), ("網頁設計", 88, 3),
                                  ("系統分析", 85, 4)):
            db.session.add(LearningCourseRecord(student_id=student.id, course_name=name, normalized_course_name=name,
                                                score=score, school_year=year, semester=1, confirmation_status="confirmed"))
        db.session.add(LearningCourseRecord(student_id=student.id, course_name="草稿課程", normalized_course_name="草稿課程",
                                            score=100, confirmation_status="draft"))
        db.session.add(Portfolio(student_id=student.id, title="暑期實習", category="internship", status="confirmed"))
        db.session.add(Portfolio(student_id=student.id, title="校園失物招領網站", category="project", status="confirmed",
                                 achievement="完成 5 個功能頁"))
        db.session.add(Portfolio(student_id=student.id, title="還沒確認的專題", category="project", status="draft"))
        db.session.add(Portfolio(student_id=student.id, title="校園黑客松", category="competition", status="confirmed",
                                 achievement="最佳技術獎"))
        db.session.add(Portfolio(student_id=student.id, title="不想放的比賽", category="competition", status="confirmed",
                                 excluded_from_package=True))
        db.session.add(CredentialRecord(student_id=student.id, credential_name="網頁設計乙級", level="乙級",
                                        issue_date=date(2025, 11, 2)))
        db.session.commit()
        yield app


def _pair():
    return User.query.filter_by(username="stu").one(), AdmissionProgram.query.one()


def test_form_a_is_filled_with_confirmed_data_only(app):
    with app.app_context():
        filled = school_form_fill.fill("表 A 自我推薦摘要表", _form_a(), *_pair())

    basic, trait, courses, projects, others, extra = _cells(filled)
    assert basic == ["一、基本資料", "申請者姓名：測試學生", "就讀學校：康寧大學；科別：資訊管理科"]
    # 專業科目排在體育前面，同類比成績；還沒確認的課不帶
    assert courses[1:] == ["1.資料庫管理（專三上，成績 92 分）", "2.程式設計（專二上，成績 90 分）", "3.網頁設計（專三上，成績 88 分）"]
    assert projects[1] == "1.專題/作業/作品集名稱：校園失物招領網站" and projects[3] == "重要成果簡述：完成 5 個功能頁"
    assert projects[5] == "2.專題/作業/作品集名稱：          "     # 表上沒問實習，不放進來（12-16）
    assert others[1:] == ["1.校園黑客松：最佳技術獎", "2.網頁設計乙級", "3.        "]   # 沒資料的那一格維持學校原樣
    joined = "\n".join(line for cell in _cells(filled) for line in cell)
    assert "草稿" not in joined and "還沒確認" not in joined and "不想放的比賽" not in joined


def test_fields_the_student_must_decide_are_left_alone(app):
    with app.app_context():
        filled = school_form_fill.fill("表 A 自我推薦摘要表", _form_a(), *_pair())

    _basic, trait, _courses, projects, _others, extra = _cells(filled)
    document = Document(io.BytesIO(filled))
    assert trait == ["二、個人特質 <限100字以內>", ""]                      # 個人特質要自己寫
    assert projects[2] == "□個人完成  □小組完成"                           # 勾選不代填
    assert extra == ["六、其他重要具體成果補充說明 <限100字以內>", "        (無則可免填)        "]
    assert document.paragraphs[-1].text.startswith("申請者親筆簽名：____")   # 簽名與日期不動
    assert document.paragraphs[1].text == "自我推薦摘要表"                   # 學校印的標題不動


def test_unknown_or_changed_forms_are_not_filled(app):
    changed = [row for row in FORM_A_LINES if not row[0].startswith("五、")]   # 學校改版：少了一個區塊
    with app.app_context():
        student, program = _pair()
        assert school_form_fill.fill("表 B 貢獻度表", _form_a(), student, program) is None      # 還不會填的表
        assert school_form_fill.fill("表 A 自我推薦摘要表", b"%PDF-1.7", student, program) is None   # 不是 Word 檔
        assert school_form_fill.fill("表 A 自我推薦摘要表", b"PK\x03\x04broken", student, program) is None
        assert school_form_fill.fill("表 A 自我推薦摘要表", _form_a(changed), student, program) is None


def test_zip_has_blank_original_and_filled_copy(app):
    blank = _form_a()
    with app.app_context():
        student, program = _pair()
        data, manifest = package_zip.build_zip(student, program, fetch=lambda url: (blank, "application/octet-stream"))

    archive = zipfile.ZipFile(io.BytesIO(data.getvalue()))
    names = {name.split("/", 1)[1]: name for name in archive.namelist()}
    assert archive.read(names["05_學校指定表件/01_表 A 自我推薦摘要表.docx"]) == blank          # 原始空白表原封不動
    filled = archive.read(names["05_學校指定表件/01_表 A 自我推薦摘要表_已帶入你的資料.docx"])
    assert "申請者姓名：測試學生" in _cells(filled)[0]
    assert any("逐項核對" in note and "親筆簽名" in note for note in manifest["notes"])
