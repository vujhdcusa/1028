import pytest
"""學生上傳自己改好的實習履歷（2026-12-01）。全部是假資料，僅為測試資料。"""
from datetime import date
from io import BytesIO

from app import create_app
from app.extensions import db
from app.models import AuditLog, ClassAdvisor, LearningProfileOutput, StudentProfile, User
from app.services import internship_uploads
from app.services.journey_service import academic_year_of
from app.services.teacher_scope import effective_school_year

FAKE_PDF = b"%PDF-1.4\n% fake test file\n%%EOF\n"


def _docx_with(*lines):
    """最小的真 Word 檔（12-02：上傳會打開 Word 檢查內文，假的 PK 開頭不再收）。僅為測試資料。"""
    from docx import Document
    document = Document()
    for line in lines:
        document.add_paragraph(line)
    buffer = BytesIO()
    document.save(buffer)
    return buffer.getvalue()


FAKE_DOCX = _docx_with("姓名：fake-stu", "僅為測試資料")


def _make_app(tmp_path, grade=4):
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True, "UPLOAD_FOLDER": str(tmp_path)})
    with app.app_context():
        db.create_all()
        users = {}
        for name, role in (("fake-stu", "student"), ("fake-other", "student"), ("fake-t", "teacher")):
            user = User(username=name, display_name=name, role=role)
            user.set_password("fake-pw")
            db.session.add(user)
            users[name] = user
        db.session.flush()
        for name in ("fake-stu", "fake-other"):
            db.session.add(StudentProfile(user_id=users[name].id, student_no=name, class_name="假班",
                                          admission_year=academic_year_of(date.today()) - (grade - 1)))
            db.session.add(AuditLog(user_id=users[name].id, action="student.welcome_done"))
        db.session.add(ClassAdvisor(teacher_id=users["fake-t"].id, class_name="假班", school_year=effective_school_year()))
        db.session.commit()
    return app


def _client(app, username):
    client = app.test_client()
    with app.app_context():
        user_id = User.query.filter_by(username=username).one().id
    with client.session_transaction() as session:
        session["user_id"] = user_id
    return client


def _post(client, data, name):
    return client.post("/student/internship-resume/upload", data={"resume_file": (BytesIO(data), name)},
                       content_type="multipart/form-data")


def test_student_uploads_versions_and_teacher_downloads(tmp_path):
    app = _make_app(tmp_path)
    student = _client(app, "fake-stu")
    assert "上傳我改好的履歷" in student.get("/student/internship-resume").get_data(as_text=True)
    assert "upload=ok" in _post(student, FAKE_PDF, "我的履歷.pdf").headers["Location"]
    assert "upload=ok" in _post(student, FAKE_DOCX, "我的履歷v2.docx").headers["Location"]
    page = student.get("/student/internship-resume").get_data(as_text=True)
    assert "我的履歷.pdf" in page and "我的履歷v2.docx" in page
    with app.app_context():
        rows = LearningProfileOutput.query.filter_by(output_type=internship_uploads.OUTPUT_TYPE).order_by(LearningProfileOutput.id).all()
        assert len(rows) == 2                       # 每次另存，不覆蓋
        first_id, student_id = rows[0].id, rows[0].student_id
    download = student.get(f"/student/internship-resume/uploads/{first_id}")
    assert download.status_code == 200 and download.data == FAKE_PDF
    assert _client(app, "fake-other").get(f"/student/internship-resume/uploads/{first_id}").status_code == 404
    teacher = _client(app, "fake-t")
    view = teacher.get(f"/teacher/students/{student_id}/internship-resume").get_data(as_text=True)
    assert "學生上傳的版本（2 份）" in view
    assert teacher.get(f"/teacher/students/{student_id}/internship-resume/uploads/{first_id}").data == FAKE_PDF


def _real_docx():
    from docx import Document
    document = Document()
    paragraph = document.add_paragraph()
    paragraph.add_run("假學生的自傳").bold = True
    document.add_paragraph("姓名：fake-stu")
    document.add_paragraph("<script>alert(1)</script> 僅為測試資料")
    table = document.add_table(rows=3, cols=2)
    table.cell(0, 0).merge(table.cell(0, 1)).text = "已修習專業核心科目"      # 左右合併
    table.cell(1, 0).text = "網頁設計"
    table.cell(1, 1).merge(table.cell(2, 1)).text = "2"                        # 上下合併
    buffer = BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def test_uploaded_files_can_be_viewed_in_the_system(tmp_path):
    app = _make_app(tmp_path)
    student = _client(app, "fake-stu")
    _post(student, _real_docx(), "改好的履歷.docx")
    _post(student, FAKE_PDF, "改好的履歷.pdf")
    _post(student, b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1old-doc" + b"\x00" * 2048, "舊版.doc")  # 12-02：太小的 .doc 當壞檔
    with app.app_context():
        rows = {r.content_json["ext"]: r.id for r in LearningProfileOutput.query.filter_by(output_type=internship_uploads.OUTPUT_TYPE)}
        student_id = User.query.filter_by(username="fake-stu").one().id
    page = student.get(f"/student/internship-resume/uploads/{rows['.docx']}/view").get_data(as_text=True)
    assert "data-upload-docx" in page and "<b>假學生的自傳</b>" in page and "網頁設計" in page
    assert 'colspan="2"' in page and 'rowspan="2"' in page                     # 合併儲存格照 Word 畫
    assert "<script>alert(1)</script>" not in page and "&lt;script&gt;" in page    # 檔案裡的字不會變成網頁程式
    pdf_page = student.get(f"/student/internship-resume/uploads/{rows['.pdf']}/view").get_data(as_text=True)
    assert "upload-preview__pdf" in pdf_page
    inline = student.get(f"/student/internship-resume/uploads/{rows['.pdf']}/inline")
    assert inline.mimetype == "application/pdf" and inline.headers["X-Content-Type-Options"] == "nosniff"
    assert student.get(f"/student/internship-resume/uploads/{rows['.docx']}/inline").status_code == 404   # 只有 PDF 能內嵌
    assert "不能在網頁上直接看" in student.get(f"/student/internship-resume/uploads/{rows['.doc']}/view").get_data(as_text=True)
    assert _client(app, "fake-other").get(f"/student/internship-resume/uploads/{rows['.docx']}/view").status_code == 404
    teacher = _client(app, "fake-t")
    assert "<b>假學生的自傳</b>" in teacher.get(f"/teacher/students/{student_id}/internship-resume/uploads/{rows['.docx']}/view").get_data(as_text=True)


def test_word_upload_is_shown_as_converted_pdf(tmp_path, monkeypatch):
    """12-01 使用者：「這個版面怎麼跑掉了」——Word 上傳後在背景轉成 PDF，檢視頁顯示 PDF（和 Word 一樣）。
    測試用假的轉檔（不開 Word）；轉不了時退回網頁轉換並寫明。"""
    import time
    app = _make_app(tmp_path)
    app.config["UPLOAD_PDF_PREVIEW"] = True
    monkeypatch.setattr(internship_uploads, "convert_to_pdf", lambda source, target: target.write_bytes(FAKE_PDF) or True)
    student = _client(app, "fake-stu")
    _post(student, _real_docx(), "改好的履歷.docx")
    with app.app_context():
        row = LearningProfileOutput.query.filter_by(output_type=internship_uploads.OUTPUT_TYPE).one()
        upload_id = row.id
        target = internship_uploads.preview_pdf_path(row)
    for _ in range(50):
        if target.exists():
            break
        time.sleep(0.05)
    page = student.get(f"/student/internship-resume/uploads/{upload_id}/view").get_data(as_text=True)
    assert "data-upload-pdf" in page and "data-upload-docx" not in page
    inline = student.get(f"/student/internship-resume/uploads/{upload_id}/inline")
    assert inline.mimetype == "application/pdf" and inline.data == FAKE_PDF
    inline.close()   # Windows：回應關掉檔案才放開，下面才能刪
    # 轉不了（沒有 Word／LibreOffice）：退回網頁轉換並說明
    target.unlink()
    monkeypatch.setattr(internship_uploads, "convert_to_pdf", lambda source, target: False)
    for _ in range(50):
        page = student.get(f"/student/internship-resume/uploads/{upload_id}/view").get_data(as_text=True)
        if "data-upload-converting" not in page:
            break
        time.sleep(0.05)
    assert "沒辦法把這份 Word 轉成 PDF" in page and "data-upload-docx" in page


def test_real_pdf_is_shown_as_page_images(tmp_path):
    """12-01：手機不能內嵌 PDF，檢視頁改成一頁一張圖；別的學生拿不到圖。"""
    from PIL import Image
    buffer = BytesIO()
    Image.new("RGB", (595, 842), "white").save(buffer, format="PDF")
    app = _make_app(tmp_path)
    student = _client(app, "fake-stu")
    _post(student, buffer.getvalue(), "改好的履歷.pdf")
    with app.app_context():
        upload_id = LearningProfileOutput.query.filter_by(output_type=internship_uploads.OUTPUT_TYPE).one().id
    page = student.get(f"/student/internship-resume/uploads/{upload_id}/view").get_data(as_text=True)
    assert "upload-preview__pages" in page and "共 1 頁" in page
    image = student.get(f"/student/internship-resume/uploads/{upload_id}/page/1")
    assert image.status_code == 200 and image.mimetype == "image/png"
    image.close()
    assert student.get(f"/student/internship-resume/uploads/{upload_id}/page/2").status_code == 404
    assert _client(app, "fake-other").get(f"/student/internship-resume/uploads/{upload_id}/page/1").status_code == 404


def test_preview_page_warns_that_typing_is_not_saved(tmp_path):
    # 12-01 使用者：全部開放，專三打的字也會存，不再出現「不會存起來」
    young = _make_app(tmp_path, grade=3)
    page = _client(young, "fake-stu").get("/student/internship-resume").get_data(as_text=True)
    assert "data-resume-notsaved" not in page and "上傳我改好的履歷" in page
    normal = _make_app(tmp_path / "g4", grade=4)
    assert "data-resume-notsaved" not in _client(normal, "fake-stu").get("/student/internship-resume").get_data(as_text=True)


@pytest.mark.usefixtures("resume_closed_from_grade5")  # 12-01 預設改成專五也能存；這裡測專五唯讀的設定
def test_upload_rejects_wrong_files_and_preview_students(tmp_path):
    app = _make_app(tmp_path)
    student = _client(app, "fake-stu")
    assert "upload=fail" in _post(student, b"just text", "履歷.txt").headers["Location"]
    assert "upload=fail" in _post(student, b"not really a pdf", "假.pdf").headers["Location"]   # 只看副檔名不算
    with app.app_context():
        assert LearningProfileOutput.query.filter_by(output_type=internship_uploads.OUTPUT_TYPE).count() == 0
    # 12-01 使用者補充：還沒到專四（試填）也能上傳；專五唯讀不收
    young = _make_app(tmp_path / "g3", grade=3)
    assert "upload=ok" in _post(_client(young, "fake-stu"), FAKE_PDF, "a.pdf").headers["Location"]
    senior = _make_app(tmp_path / "g5", grade=5)
    assert "upload=closed" in _post(_client(senior, "fake-stu"), FAKE_PDF, "a.pdf").headers["Location"]


def test_upload_rejects_broken_blank_and_other_students_files(tmp_path):
    """12-02 夜間防呆測試：壞檔、空白範本、別人的履歷、有密碼的檔原本都被收下。全部是假資料，僅為測試資料。"""
    app = _make_app(tmp_path)
    student = _client(app, "fake-stu")
    cases = [
        (b"PK\x03\x04broken-zip", "壞掉.docx"),                                  # 開頭像 Word 但打不開
        (_docx_with("姓名：", "學號："), "空白範本.docx"),                       # 沒有本人姓名或學號
        (_docx_with("姓名：fake-stu", "學號：111534999"), "別人的.docx"),        # 出現別的學號
        (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1encrypted", "有密碼.docx"),           # 加密的 Word 是 OLE 開頭
        (b"%PDF-1.4\n" + b"0" * 2048, "只剩一半.pdf"),                           # 沒有 %%EOF
        (b"%PDF-1.4\n/Encrypt 1 0 R\n%%EOF\n", "有密碼.pdf"),
    ]
    for data, name in cases:
        assert "upload=fail" in _post(student, data, name).headers["Location"], name
    with app.app_context():
        assert LearningProfileOutput.query.filter_by(output_type=internship_uploads.OUTPUT_TYPE).count() == 0
    assert "upload=ok" in _post(student, FAKE_DOCX, "我自己的.docx").headers["Location"]


def test_password_word_gets_a_clear_message(tmp_path):
    app = _make_app(tmp_path)
    with app.app_context():
        student = User.query.filter_by(username="fake-stu").one()
        upload = type("U", (), {"filename": "有密碼.docx", "stream": BytesIO(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1x")})()
        with pytest.raises(internship_uploads.UploadError, match="密碼"):
            internship_uploads.save(student, upload)


TOTAL = f"abs_{len(__import__('app.services.internship_resume_draft', fromlist=['x']).ABSENCE_ROWS) - 1}"  # 12-02：總計在最後一格


@pytest.mark.parametrize("values, ok", [
    ({"abs_0": "3", "abs_1": "2", TOTAL: "5"}, True),
    ({"abs_0": "3", "abs_1": "2", TOTAL: "4"}, True),       # 遲到不一定算進總計
    ({"abs_0": "3", "abs_1": "2", TOTAL: "100"}, False),    # 總計比各項加起來多
    ({"abs_0": "3", TOTAL: "1"}, False),                    # 總計比其中一項少
    ({"abs_0": "-5"}, False), ({"abs_0": "很多"}, False), ({"abs_0": "1.5"}, False), ({"abs_0": "999999"}, False),
    ({"abs_0": ""}, True),
])
def test_absence_hours_are_checked_on_the_server(values, ok):
    from app.services import internship_resume_draft
    if ok:
        internship_resume_draft.check_absence(values)
    else:
        with pytest.raises(ValueError):
            internship_resume_draft.check_absence(values)


def test_absence_accepts_the_unit_the_page_adds_and_credits_are_checked():
    from app.services import internship_resume_draft
    internship_resume_draft.check_absence({"abs_0": "3節", "abs_1": "2節", TOTAL: "5節"})
    internship_resume_draft.check_credits({"credit_3-1": "2", "credit_4-0": "1.5", "credit_5-2": "", "credit_6-1": "3/3"})
    for bad in ("-3", "21", "abc", "1.25", "3/3/3", "3/-1"):
        with pytest.raises(ValueError):
            internship_resume_draft.check_credits({"credit_3-1": bad})


def test_empty_and_tiny_doc_get_clear_messages(tmp_path):
    """12-02 第二輪：0 位元組要說「檔案是空的」；12 位元組的亂碼 .doc 不能收。僅為測試資料。"""
    app = _make_app(tmp_path)
    with app.app_context():
        student = User.query.filter_by(username="fake-stu").one()
        for data, name, word in ((b"", "空的.docx", "空的"), (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1abcd", "亂碼.doc", "損壞")):
            upload = type("U", (), {"filename": name, "stream": BytesIO(data)})()
            with pytest.raises(internship_uploads.UploadError, match=word):
                internship_uploads.save(student, upload)
