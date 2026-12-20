"""學校的 Word 表變成範本（2026-12-20）。Word 都是程式當場做的假表，帳號與內容僅為測試資料。"""
import io
import zipfile

import pytest
from docx import Document

from app.extensions import db
from app.models import AdmissionProgram, AdmissionRequiredForm, AuditLog, StudentSchoolForm, StudentTarget, User
from app.services import package_zip, word_template
from app.services.admission_required_forms import required_forms
from tests.test_autobiography import app as base_app, login  # noqa: F401


def school_word(photo=True):
    """假的學校空白表：底線空格、□、限字數空行、欄位標題、照片格、簽名與日期。"""
    document = Document()
    document.add_paragraph("測試大學 報名資料表（僅為測試資料）")
    line = document.add_paragraph("考生姓名：")
    line.add_run("          ").underline = True
    line.add_run("；身分證字號：")
    line.add_run("          ").underline = True
    document.add_paragraph("就讀學校：__________　科別：______")
    document.add_paragraph("是否住校：□是  □否")
    table = document.add_table(rows=4, cols=3)
    for column, text in enumerate(("年度", "擔任職務", "工作內容<限50字以內>")):
        table.cell(0, column).text = text
    merged = table.cell(1, 0).merge(table.cell(2, 0))
    merged.text = "專四"
    table.cell(3, 0).text = "專五"
    side = document.add_table(rows=2, cols=3)
    side.cell(0, 0).text, side.cell(1, 0).text = "興趣專長", "聯絡電話"
    if photo:
        side.cell(0, 2).merge(side.cell(1, 2)).text = "請貼二吋照片"
    document.add_paragraph("一、個人特質 <限20字以內>")
    document.add_paragraph("")
    document.add_paragraph("考生親筆簽名：____________  日期：_____年_____月_____日")
    stream = io.BytesIO()
    document.save(stream)
    return stream.getvalue()


def texts(content):
    document = Document(io.BytesIO(content))
    return [p.text for p in document.paragraphs] + [c.text for t in document.tables for r in t.rows for c in r.cells]


def with_text(text):
    document = Document()
    document.add_paragraph(text)
    stream = io.BytesIO()
    document.save(stream)
    return stream.getvalue()


def test_blanks_are_found_by_layout_and_private_ones_are_left_alone():
    marked, fields, auto = word_template.prepare(school_word())
    assert auto is True
    assert [(row["label"], row["kind"]) for row in fields.values()] == [
        ("考生姓名", "text"), ("就讀學校", "text"), ("科別", "text"), ("是", "check"), ("否", "check"),
        ("擔任職務", "text"), ("工作內容", "text"), ("擔任職務", "text"), ("工作內容", "text"), ("擔任職務", "text"), ("工作內容", "text"),
        ("興趣專長", "text"), ("照片", "photo"), ("個人特質", "text")]
    assert [row["max"] for row in fields.values() if row["label"] in ("工作內容", "個人特質")] == [50, 50, 50, 20]
    everything = "\n".join(texts(marked))
    assert "身分證字號：          " in everything and "簽名：____________  日期：_____年_____月_____日" in everything


def test_unfilled_output_is_the_same_as_the_school_file():
    original = school_word()
    marked, fields, _ = word_template.prepare(original)
    assert texts(word_template.render(marked, fields, {})) == texts(original)


def test_grey_hint_keeps_its_colour_when_unfilled_and_is_replaced_when_filled():
    from docx.shared import RGBColor
    document = Document()
    line = document.add_paragraph("參與競賽表現：")
    for text in ("     ", "(無者免填)", "     "):
        run = line.add_run(text)
        run.underline = True
        if text.strip():
            run.font.color.rgb = RGBColor(0xA6, 0xA6, 0xA6)
    stream = io.BytesIO()
    document.save(stream)
    marked, fields, _ = word_template.prepare(stream.getvalue())
    runs = {run.text: run.font.color.rgb for run in Document(io.BytesIO(word_template.render(marked, fields, {}))).paragraphs[0].runs}
    assert runs["(無者免填)"] == RGBColor(0xA6, 0xA6, 0xA6) and runs["     "] is None
    filled = Document(io.BytesIO(word_template.render(marked, fields, {"參與競賽表現": "校內第一名"}))).paragraphs[0]
    assert filled.text == "參與競賽表現：校內第一名" and all(run.font.color.rgb is None for run in filled.runs if run.text)


def test_filled_text_keeps_the_underline_and_special_characters():
    marked, fields, _ = word_template.prepare(school_word())
    content = word_template.render(marked, fields, {"考生姓名": "測試 <A&B> {{ 就讀學校 }}", "勾選_是": "1", "個人特質": "第一行\n第二行"})
    document = Document(io.BytesIO(content))
    run = next(r for r in document.paragraphs[1].runs if "測試" in r.text)
    assert run.text == "測試 <A&B> {{ 就讀學校 }}" and run.underline     # 學生打的標記不會被執行
    assert "是否住校：■是  □否" in texts(content) and "第一行\n第二行" in texts(content)


@pytest.mark.parametrize("text, reason", [
    ("{% for x in y %}", "不認得的標記"), ("{{ ''.__class__ }}", "寫法不對"), ("{{ 姓名.upper() }}", "寫法不對"),
    ("{{ 1姓名 }}", "寫法不對"), ("{{ 姓名 }", "少了括號"), ("一般文章，沒有空格", "找不到可以填的空格")])
def test_bad_marks_are_refused_in_plain_words(text, reason):
    with pytest.raises(ValueError, match=reason):
        word_template.prepare(with_text(text))


def test_code_hidden_in_a_header_is_refused():
    document = Document()
    document.add_paragraph("姓名：{{ 姓名 }}")
    document.sections[0].header.paragraphs[0].text = "{{ cycler.__init__ }}"
    stream = io.BytesIO()
    document.save(stream)
    with pytest.raises(ValueError, match="寫法不對"):
        word_template.prepare(stream.getvalue())


def test_marks_moved_by_the_administrator_are_used_as_they_are():
    _, known, _ = word_template.prepare(school_word())
    content, fields, auto = word_template.prepare(with_text("姓名：{{ 考生姓名 }} {{ 勾選_同意 }}同意 {{ 照片 }} {{ 綽號 }}"), known)
    assert auto is False and list(fields) == ["考生姓名", "勾選_同意", "照片", "綽號"]
    assert fields["考生姓名"]["blank"] == " " * 10 and [row["kind"] for row in fields.values()] == ["text", "check", "photo", "text"]


@pytest.fixture()
def app(base_app, tmp_path):  # noqa: F811
    base_app.config["UPLOAD_FOLDER"] = str(tmp_path / "uploads")
    with base_app.app_context():
        admin = User(username="boss", display_name="測試管理員", role="admin")
        admin.set_password("test-only-Pass1")
        program = AdmissionProgram(program_code="WT-1", admission_year=115, school_name="測試大學", department_name="資訊管理系",
                                   admission_category="日間部申請入學", status="published")
        program.required_form_rows = [AdmissionRequiredForm(label="報名資料表", status="confirmed", filled_by="student")]
        db.session.add_all([admin, program])
        db.session.flush()
        student = User.query.filter_by(username="stu").one()
        db.session.add(StudentTarget(student_id=student.id, rule_version_id=program.id, preference_rank=1))
        db.session.commit()
        base_app.config["TEST_PROGRAM"] = program.id
    return base_app


def admin_client(app):
    client = app.test_client()
    with app.app_context():
        admin_id = User.query.filter_by(username="boss").one().id
    with client.session_transaction() as session:
        session["user_id"] = admin_id
    return client


def upload(client, pid, content, name="報名表.docx"):
    return client.post(f"/admin/programs/{pid}/word-templates/1", data={"file": (io.BytesIO(content), name)},
                       content_type="multipart/form-data", follow_redirects=True)


def test_student_can_fill_only_after_approval_and_download_the_school_word(app):
    pid = app.config["TEST_PROGRAM"]
    admin, student = admin_client(app), login(app)
    fill = f"/student/targets/{pid}/school-forms/1/fill"
    page = upload(admin, pid, school_word())
    assert page.status_code == 200 and "找到 14 格" in page.get_data(as_text=True) and "wt-tag" in page.get_data(as_text=True)
    assert student.get(fill).status_code == 404                                  # 還沒核准，學生看不到
    assert "試填" in admin.get(f"/admin/programs/{pid}/word-templates/1/1").get_data(as_text=True)
    assert "測試填寫" in "\n".join(texts(admin.get(f"/admin/programs/{pid}/word-templates/1/1/sample.docx").data))
    admin.post(f"/admin/programs/{pid}/word-templates/1/1/approve")
    assert "使用中：第 1 版" in admin.get(f"/admin/programs/{pid}/word-templates").get_data(as_text=True)

    page = student.get(fill).get_data(as_text=True)
    assert "data-word-template" in page and "康寧大學" in page                    # 認得的格子先帶好
    assert fill in student.get(f"/student/targets/{pid}").get_data(as_text=True)
    response = student.post(fill, data={"f_0": "測試學生", "f_3": "1", "f_13": "細心", "f_99": "不該收", "go": "download"})
    assert response.status_code == 200 and response.mimetype == word_template.DOCX
    done = texts(response.data)
    assert any(line.startswith("考生姓名：測試學生") for line in done) and "是否住校：■是  □否" in done and "細心" in done
    with app.app_context():
        row = StudentSchoolForm.query.one()
        assert row.answers_json == {"values": {"考生姓名": "測試學生", "勾選_是": "1", "個人特質": "細心"}}
        assert {"word_template.add", "word_template.approve"} <= {log.action for log in AuditLog.query}
        program = db.session.get(AdmissionProgram, pid)                          # 打包用同一份
        result = package_zip.school_form(User.query.filter_by(username="stu").one(), program, 1)
        assert result["extension"] == "docx" and result["filled"] and "細心" in texts(result["content"])

    admin.post(f"/admin/programs/{pid}/word-templates/1/1/stop")
    assert student.get(fill).status_code == 404
    with app.app_context():
        assert StudentSchoolForm.query.count() == 1                              # 停用不刪學生寫的內容


def test_too_long_text_is_not_saved_and_stays_on_the_page(app):
    pid = app.config["TEST_PROGRAM"]
    admin, student = admin_client(app), login(app)
    upload(admin, pid, school_word())
    admin.post(f"/admin/programs/{pid}/word-templates/1/1/approve")
    response = student.post(f"/student/targets/{pid}/school-forms/1/fill", data={"f_13": "字" * 21})
    page = response.get_data(as_text=True)
    assert response.status_code == 400 and "「個人特質」最多 20 個字，現在是 21 個字" in page and "字" * 21 in page
    with app.app_context():
        assert StudentSchoolForm.query.count() == 0


def test_photo_goes_into_the_word_but_is_not_kept(app, tmp_path):
    from PIL import Image
    pid = app.config["TEST_PROGRAM"]
    admin, student = admin_client(app), login(app)
    upload(admin, pid, school_word())
    admin.post(f"/admin/programs/{pid}/word-templates/1/1/approve")
    fill, stream = f"/student/targets/{pid}/school-forms/1/fill", io.BytesIO()
    Image.new("RGB", (300, 400), "navy").save(stream, "PNG")
    response = student.post(fill, data={"photo": (io.BytesIO(stream.getvalue()), "測試.png"), "go": "download"}, content_type="multipart/form-data")
    with zipfile.ZipFile(io.BytesIO(response.data)) as archive:
        assert any(name.startswith("word/media/") for name in archive.namelist())
    assert not [path for path in (tmp_path / "uploads").rglob("*") if path.suffix in {".png", ".jpg", ".jpeg"}]
    for name, content, reason in (("a.exe", b"MZ", "只接受 JPG 或 PNG"), ("a.png", b"MZ" + b"0" * 20, "不符"), ("a.png", b"", "空的")):
        bad = student.post(fill, data={"photo": (io.BytesIO(content), name)}, content_type="multipart/form-data")
        assert bad.status_code == 400 and reason in bad.get_data(as_text=True)


def test_wrong_files_are_refused_with_the_next_step(app):
    pid, admin = app.config["TEST_PROGRAM"], admin_client(app)
    macro = io.BytesIO(school_word())
    with zipfile.ZipFile(macro, "a") as archive:
        archive.writestr("word/vbaProject.bin", b"x")
    plain = io.BytesIO()
    with zipfile.ZipFile(plain, "w") as archive:
        archive.writestr("a.txt", "x")
    for name, content, reason in (("表.doc", b"\xd0\xcf", "另存新檔"), ("表.pdf", b"%PDF", "只接受 Word 檔"), ("表.docx", b"", "空的"),
                                  ("表.docx", b"MZ123", "不符"), ("表.docx", plain.getvalue(), "這不是 Word 檔"),
                                  ("表.docx", macro.getvalue(), "巨集"), ("表.docx", b"PK\x03\x04broken", "打不開")):
        assert reason in upload(admin, pid, content, name).get_data(as_text=True), (name, reason)
    with app.app_context():
        program = db.session.get(AdmissionProgram, pid)
        assert word_template.history(program, required_forms(program)["items"][0])["versions"] == []


def test_only_administrators_can_manage_templates(app):
    pid, student = app.config["TEST_PROGRAM"], login(app)
    upload(admin_client(app), pid, school_word())
    for url in ("", "/1/1", "/1/1/marked.docx"):
        assert student.get(f"/admin/programs/{pid}/word-templates{url}").status_code == 403
    assert student.post(f"/admin/programs/{pid}/word-templates/1/1/approve").status_code == 403
    assert admin_client(app).get(f"/admin/programs/{pid}/word-templates/1/9").status_code == 404
