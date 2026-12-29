"""學生上傳自己改好的備審（2026-12-28 使用者：「備審上傳 Word 要加，PDF 刪掉」）。全部是假資料，僅為測試資料；不連線。"""
from datetime import date
from io import BytesIO

import pytest

from app import create_app
from app.extensions import db
from app.models import (AdmissionProgram, AuditLog, ClassAdvisor, LearningProfileOutput, StudentProfile, StudentTarget,
                        User)
from app.services import internship_uploads, package_uploads
from app.services.journey_service import academic_year_of
from app.services.teacher_scope import effective_school_year

FAKE_PDF = b"%PDF-1.4\n% fake test file\n%%EOF\n"
OLD_DOC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1old-doc" + b"\x00" * 2048     # 舊版 Word（.doc）的開頭，僅為測試資料


def _docx(*lines):
    """最小的真 Word 檔。僅為測試資料。"""
    from docx import Document
    document = Document()
    for line in lines:
        document.add_paragraph(line)
    buffer = BytesIO()
    document.save(buffer)
    return buffer.getvalue()


FAKE_DOCX = _docx("假學生的備審資料", "僅為測試資料")


def _make_app(tmp_path):
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True, "UPLOAD_FOLDER": str(tmp_path)})
    with app.app_context():
        db.create_all()
        users = {}
        for name, role, title in (("fake-stu", "student", None), ("fake-other", "student", None),
                                  ("fake-t", "teacher", None), ("fake-t2", "teacher", None),
                                  ("fake-chief", "staff", "主任"), ("fake-vice", "staff", "副主任"),
                                  ("fake-asst", "staff", "科助"), ("fake-admin", "admin", None)):
            user = User(username=name, display_name=name, role=role, job_title=title)
            user.set_password("fake-pw")
            db.session.add(user)
            users[name] = user
        db.session.flush()
        year = academic_year_of(date.today()) - 4
        for name, class_name in (("fake-stu", "假班"), ("fake-other", "別班")):
            db.session.add(StudentProfile(user_id=users[name].id, student_no=name, class_name=class_name, admission_year=year))
            db.session.add(AuditLog(user_id=users[name].id, action="student.welcome_done"))
        db.session.add(ClassAdvisor(teacher_id=users["fake-t"].id, class_name="假班", school_year=effective_school_year()))
        db.session.add(ClassAdvisor(teacher_id=users["fake-t2"].id, class_name="別班", school_year=effective_school_year()))
        for code, department in (("FAKE-A", "假資管系"), ("FAKE-B", "假企管系")):
            program = AdmissionProgram(school_name="假科技大學", department_name=department, admission_year=115,
                                       program_code=code, status="published")
            db.session.add(program)
            db.session.flush()
            db.session.add(StudentTarget(student_id=users["fake-stu"].id, rule_version_id=program.id))
        db.session.commit()
    return app


def _ids(app):
    with app.app_context():
        programs = [p.id for p in AdmissionProgram.query.order_by(AdmissionProgram.id)]
        return programs[0], programs[1], User.query.filter_by(username="fake-stu").one().id


def _client(app, username):
    client = app.test_client()
    with app.app_context():
        user_id = User.query.filter_by(username=username).one().id
    with client.session_transaction() as session:
        session["user_id"] = user_id
    return client


def _post(client, program_id, data, name):
    files = {"package_file": (BytesIO(data), name)} if name is not None else {}
    return client.post(f"/student/targets/{program_id}/package-upload", data=files, content_type="multipart/form-data")


def _rows(app):
    with app.app_context():
        return [(r.id, dict(r.content_json)) for r in LearningProfileOutput.query
                .filter_by(output_type=package_uploads.OUTPUT_TYPE).order_by(LearningProfileOutput.id)]


def test_student_page_shows_upload_block_and_plain_empty_text(tmp_path):
    app = _make_app(tmp_path)
    first, _, _ = _ids(app)
    page = _client(app, "fake-stu").get(f"/student/targets/{first}").get_data(as_text=True)
    assert "上傳我改好的備審" in page
    assert "在 Word 改好後傳回來，導師看得到這一份；舊的不會被蓋掉。" in page
    assert "你還沒有上傳過改好的備審。" in page                       # 沒有上傳時有一句白話，不是空白
    start = page.index('id="package-upload"')
    block = page[start:page.index("</section>", start)]
    assert "<details" not in block and 'accept=".docx,.doc,' in block and ".pdf" not in block


def test_upload_keeps_every_version_and_stays_with_its_program(tmp_path):
    app = _make_app(tmp_path)
    first, second, student_id = _ids(app)
    student = _client(app, "fake-stu")
    for data, name in ((FAKE_DOCX, "我的備審.docx"), (FAKE_DOCX, "我的備審.docx"), (OLD_DOC, "舊版備審.doc")):
        location = _post(student, first, data, name).headers["Location"]
        assert "uploaded=ok" in location and location.endswith("#package-upload")
        with app.app_context():   # 12-28 大測試 S-05：1 分鐘內重複送同一份只留一筆，所以把剛存的往前挪，當成隔了一陣子才再傳
            from datetime import timedelta
            for row in LearningProfileOutput.query.all():
                row.created_at = row.created_at - timedelta(seconds=61)
            db.session.commit()
    rows = _rows(app)
    assert len(rows) == 3                                               # 同一個檔隔一陣子再傳也各存一筆，舊的不覆蓋
    assert all(content["program_id"] == first for _, content in rows)
    assert len({content["stored"] for _, content in rows}) == 3
    folder = tmp_path / "package-uploads" / str(student_id)
    assert sorted(p.suffix for p in folder.iterdir()) == [".doc", ".docx", ".docx"]
    assert not (tmp_path / "internship-resume-uploads").exists()        # 不和實習履歷的檔放在一起
    page = student.get(f"/student/targets/{first}?uploaded=ok").get_data(as_text=True)
    assert "已上傳，導師現在看得到這一份。" in page and "舊版備審.doc" in page and page.count("我的備審.docx</a>") == 2
    assert page.index("舊版備審.doc") < page.index("我的備審.docx")     # 新的在上面
    other_program = student.get(f"/student/targets/{second}").get_data(as_text=True)
    assert "我的備審.docx" not in other_program and "你還沒有上傳過改好的備審。" in other_program
    download = student.get(f"/student/package-uploads/{rows[0][0]}")
    assert download.status_code == 200 and download.data == FAKE_DOCX
    assert "attachment" in download.headers["Content-Disposition"]
    download.close()
    with app.app_context():
        logs = AuditLog.query.filter_by(action="student.package_upload").all()
        assert len(logs) == 3 and {log.user_id for log in logs} == {student_id}
        from app.services import audit_service
        assert audit_service.label("student.package_upload") == "上傳改好的備審"
        # 實習履歷那一邊的清單不會混進備審上傳
        assert internship_uploads.list_for(db.session.get(User, student_id)) == []


@pytest.mark.parametrize("data, name, word", [
    (None, None, "請選一個檔案"),                                       # 沒選檔
    (b"", "空的.docx", "空的"),                                         # 空檔
    (FAKE_PDF, "備審.pdf", "只收 Word"),                                # PDF 不收（使用者 12-28）
    (b"just text", "備審.txt", "只收 Word"),                            # 錯類型
    (FAKE_PDF, "改副檔名.docx", "不是 Word"),                           # PDF 改副檔名偽裝
    (b"MZ\x90\x00" + b"0" * 64, "程式.docx", "不是 Word"),              # 執行檔改副檔名偽裝
    (b"PK\x03\x04broken-zip", "壞掉.docx", "損壞"),                     # 開頭像 Word 但打不開
    (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1encrypted", "有密碼.docx", "密碼"),
    (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1abcd", "亂碼.doc", "損壞"),
    (b"PK\x03\x04" + b"0" * (30 * 1024 * 1024), "太大.docx", "30 MB"),  # 超過 30 MB（使用者 12-28 把上限從 10 改 30）
], ids=["no-file", "empty", "pdf", "txt", "pdf-as-docx", "exe-as-docx", "broken", "password", "tiny-doc", "too-big"])
def test_bad_files_are_refused_with_a_plain_sentence(tmp_path, data, name, word):
    app = _make_app(tmp_path)
    app.config["MAX_CONTENT_LENGTH"] = 64 * 1024 * 1024  # 讓超過 30 MB 的檔進得來，驗的是備審自己的上限
    first, _, _ = _ids(app)
    student = _client(app, "fake-stu")
    response = _post(student, first, data, name)
    assert response.status_code == 302 and "uploaded=fail" in response.headers["Location"]
    page = student.get(response.headers["Location"])
    text = page.get_data(as_text=True)
    assert page.status_code == 200 and "沒有上傳成功：" in text and word in text     # 回到原頁說原因，不是錯誤頁
    assert _rows(app) == []
    assert not (tmp_path / "package-uploads").exists()


def test_strange_file_names_are_safe(tmp_path):
    app = _make_app(tmp_path)
    first, _, student_id = _ids(app)
    student = _client(app, "fake-stu")
    names = ["../../etc/passwd<img src=x onerror=alert(1)>.docx", "..\\..\\壞\t檔 名;&'.docx", "長" * 300 + ".docx"]
    for name in names:
        assert "uploaded=ok" in _post(student, first, FAKE_DOCX, name).headers["Location"], name
    # 檔名裡夾換行：不管收不收，都是回到原頁（不是錯誤頁）
    assert _post(student, first, FAKE_DOCX, "壞\r\n檔.docx").status_code == 302
    rows = _rows(app)[:3]
    for _, content in rows:
        assert "/" not in content["name"] and "\\" not in content["name"] and len(content["name"]) <= 120
        assert content["name"].isprintable() and content["name"].endswith(".docx") or len(content["name"]) == 120
        assert len(content["stored"]) == 32 + len(".docx")                 # 存檔一律用系統產生的隨機名
    assert [p.parent.name for p in (tmp_path / "package-uploads").rglob("*.docx")] == [str(student_id)] * 3
    page = student.get(f"/student/targets/{first}").get_data(as_text=True)
    assert "<img src=x" not in page and "&lt;img src=x" in page          # 檔名裡的標記只會當成字顯示
    for upload_id, _ in rows:                                              # 奇怪檔名也下載得回來，不出錯
        response = student.get(f"/student/package-uploads/{upload_id}")
        assert response.status_code == 200
        response.close()


def _real_docx():
    from docx import Document
    document = Document()
    document.add_paragraph().add_run("假學生的備審").bold = True
    document.add_paragraph("<script>alert(1)</script> 僅為測試資料")
    table = document.add_table(rows=2, cols=2)
    table.cell(0, 0).merge(table.cell(0, 1)).text = "競賽成果"
    table.cell(1, 0).text = "網頁設計"
    buffer = BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def test_view_page_escapes_what_is_inside_the_word_file(tmp_path):
    app = _make_app(tmp_path)
    first, _, student_id = _ids(app)
    student = _client(app, "fake-stu")
    _post(student, first, _real_docx(), "改好的備審.docx")
    _post(student, first, OLD_DOC, "舊版.doc")
    ids = {content["ext"]: upload_id for upload_id, content in _rows(app)}
    page = student.get(f"/student/package-uploads/{ids['.docx']}/view").get_data(as_text=True)
    assert "data-upload-docx" in page and "<b>假學生的備審</b>" in page and 'colspan="2"' in page
    assert "<script>alert(1)</script>" not in page and "&lt;script&gt;" in page    # 檔案裡的字不會變成網頁程式
    assert "改好的備審.docx｜備審｜" in page and "假科技大學 假資管系 的備審" in page
    assert "不能在網頁上直接看" in student.get(f"/student/package-uploads/{ids['.doc']}/view").get_data(as_text=True)
    assert student.get(f"/student/package-uploads/{ids['.docx']}/inline").status_code == 404   # 還沒有轉好的預覽
    assert student.get(f"/student/package-uploads/{ids['.docx']}/page/1").status_code == 404
    teacher = _client(app, "fake-t")
    view = teacher.get(f"/teacher/students/{student_id}/package-uploads/{ids['.docx']}/view").get_data(as_text=True)
    assert "<b>假學生的備審</b>" in view and "&lt;script&gt;" in view and "<script>alert(1)</script>" not in view


def test_word_is_shown_as_pages_once_converted(tmp_path, monkeypatch):
    """Word 上傳後在背景轉成頁面（沿用實習履歷的做法）；測試用假的轉檔，不開 Word。"""
    import time
    app = _make_app(tmp_path)
    app.config["UPLOAD_PDF_PREVIEW"] = True
    monkeypatch.setattr(internship_uploads, "convert_to_pdf", lambda source, target: target.write_bytes(FAKE_PDF) or True)
    first, _, _ = _ids(app)
    student = _client(app, "fake-stu")
    _post(student, first, _real_docx(), "改好的備審.docx")
    with app.app_context():
        row = LearningProfileOutput.query.filter_by(output_type=package_uploads.OUTPUT_TYPE).one()
        upload_id, target = row.id, internship_uploads.preview_pdf_path(row)
    assert target.parent.parent.name == "package-uploads"
    for _ in range(50):
        if target.exists():
            break
        time.sleep(0.05)
    page = student.get(f"/student/package-uploads/{upload_id}/view").get_data(as_text=True)
    assert "data-upload-pdf" in page and "data-upload-docx" not in page
    inline = student.get(f"/student/package-uploads/{upload_id}/inline")
    assert inline.mimetype == "application/pdf" and inline.data == FAKE_PDF
    assert inline.headers["X-Content-Type-Options"] == "nosniff"
    inline.close()


def test_teacher_sees_newest_first_and_plain_text_when_nothing(tmp_path):
    app = _make_app(tmp_path)
    first, second, student_id = _ids(app)
    teacher = _client(app, "fake-t")
    page = teacher.get(f"/teacher/students/{student_id}").get_data(as_text=True)
    assert page.count("學生自己上傳的最後版本") == 2 and page.count("學生還沒有上傳自己改好的備審。") == 2
    student = _client(app, "fake-stu")
    _post(student, first, FAKE_DOCX, "第一版.docx")
    _post(student, first, FAKE_DOCX, "第二版.docx")
    page = teacher.get(f"/teacher/students/{student_id}").get_data(as_text=True)
    block = page[page.index(f'id="teacher-target-{first}"'):page.index(f'id="teacher-target-{second}"')]
    assert "學生自己上傳的最後版本（2 份）" in block and block.index("第二版.docx") < block.index("第一版.docx")
    assert "<details" not in block[block.index("data-package-uploads"):block.index("第一版.docx")]
    assert page.count("學生還沒有上傳自己改好的備審。") == 1             # 另一個校系還是那句白話
    upload_id = _rows(app)[0][0]
    download = teacher.get(f"/teacher/students/{student_id}/package-uploads/{upload_id}")
    assert download.status_code == 200 and download.data == FAKE_DOCX
    download.close()


def test_every_role_gets_only_what_it_may_see(tmp_path):
    app = _make_app(tmp_path)
    first, _, student_id = _ids(app)
    _post(_client(app, "fake-stu"), first, FAKE_DOCX, "我的備審.docx")
    upload_id = _rows(app)[0][0]
    with app.app_context():
        other_id = User.query.filter_by(username="fake-other").one().id
        resume = LearningProfileOutput(student_id=student_id, output_type=internship_uploads.OUTPUT_TYPE,
                                       content_json={"name": "履歷.docx", "stored": "x.docx", "size": 1, "ext": ".docx"},
                                       source_snapshot_json={})
        db.session.add(resume)
        db.session.commit()
        resume_id = resume.id
    tails = ("/view", "/page/1", "/inline", "")
    student_urls = [f"/student/package-uploads/{upload_id}{tail}" for tail in tails]
    teacher_urls = [f"/teacher/students/{student_id}/package-uploads/{upload_id}{tail}" for tail in tails]
    staff_urls = [f"/staff/students/{student_id}/package-uploads/{upload_id}{tail}" for tail in tails]

    def statuses(username, urls):
        client = _client(app, username) if username else app.test_client()
        out = []
        for url in urls:
            response = client.get(url)
            out.append(response.status_code)
            response.close()
        return out

    # 本人：看得到、下載得到（還沒轉成頁面圖，所以單頁圖與直接顯示是 404）
    assert statuses("fake-stu", student_urls) == [200, 404, 404, 200]
    # 別的學生：一律找不到；也不能傳到不是自己目標的校系
    assert statuses("fake-other", student_urls) == [404] * 4
    assert _post(_client(app, "fake-other"), first, FAKE_DOCX, "偷傳.docx").status_code == 404
    # 自己班的導師看得到；別班導師 403
    assert statuses("fake-t", teacher_urls) == [200, 404, 404, 200]
    assert statuses("fake-t2", teacher_urls) == [403] * 4
    # 導師拿這位學生的編號去配別的學生、或拿實習履歷的編號來開，都找不到
    assert statuses("fake-t2", [f"/teacher/students/{other_id}/package-uploads/{upload_id}{tail}" for tail in tails]) == [404] * 4
    assert statuses("fake-t", [f"/teacher/students/{student_id}/package-uploads/{resume_id}{tail}" for tail in tails]) == [404] * 4
    assert statuses("fake-stu", [f"/student/package-uploads/{resume_id}{tail}" for tail in tails]) == [404] * 4
    # 科主任、副主任看得到（比照自傳）；科助一律 403
    assert statuses("fake-chief", staff_urls) == [200, 404, 404, 200]
    assert statuses("fake-vice", staff_urls) == [200, 404, 404, 200]
    assert statuses("fake-asst", staff_urls) == [403] * 4
    # 身分不對的人打網址：403；沒登入：401
    for username in ("fake-stu", "fake-other", "fake-admin", "fake-chief", "fake-asst"):
        assert statuses(username, teacher_urls) == [403] * 4, username
    for username in ("fake-stu", "fake-t", "fake-admin"):
        assert statuses(username, staff_urls) == [403] * 4, username
    for username in ("fake-t", "fake-chief", "fake-asst", "fake-admin"):
        assert statuses(username, student_urls) == [403] * 4, username
        assert _post(_client(app, username), first, FAKE_DOCX, "不是學生.docx").status_code == 403
    assert statuses(None, student_urls + teacher_urls + staff_urls) == [401] * 12
    assert len(_rows(app)) == 1                                           # 上面那些亂傳的都沒有存進去
    with app.app_context():
        assert AuditLog.query.filter_by(action="staff.package_upload_view").count() == 2
        assert AuditLog.query.filter_by(action="staff.package_upload_download").count() == 2


def test_chief_page_lists_uploads_and_assistant_page_does_not(tmp_path):
    app = _make_app(tmp_path)
    first, _, student_id = _ids(app)
    chief = _client(app, "fake-chief")
    assert "學生還沒有上傳自己改好的備審。" in chief.get(f"/staff/students/{student_id}").get_data(as_text=True)
    _post(_client(app, "fake-stu"), first, FAKE_DOCX, "我的備審.docx")
    upload_id = _rows(app)[0][0]
    page = chief.get(f"/staff/students/{student_id}").get_data(as_text=True)
    assert "學生自己上傳的最後版本" in page and "我的備審.docx" in page
    assert f"/staff/students/{student_id}/package-uploads/{upload_id}/view" in page
    assistant = _client(app, "fake-asst").get(f"/staff/students/{student_id}")
    text = assistant.get_data(as_text=True)
    assert assistant.status_code == 200 and "我的備審.docx" not in text and "學生自己上傳的最後版本" not in text


def _set_target(app, program_id, *, favorite=None, delete=False):
    """把假學生的某個校系移回收藏，或整個從目標拿掉。僅為測試資料。"""
    with app.app_context():
        student_id = User.query.filter_by(username="fake-stu").one().id
        target = StudentTarget.query.filter_by(student_id=student_id, rule_version_id=program_id).one()
        if delete:
            db.session.delete(target)
        else:
            target.is_favorite = favorite
        db.session.commit()


def test_favorite_program_cannot_upload_and_page_says_why(tmp_path):
    """收藏（還沒排進志願序）的校系導師看不到，所以學生端不給傳，畫面講的話和導師端一致。"""
    app = _make_app(tmp_path)
    first, second, student_id = _ids(app)
    _set_target(app, first, favorite=True)
    student = _client(app, "fake-stu")
    page = student.get(f"/student/targets/{first}").get_data(as_text=True)
    start = page.index('id="package-upload"')
    block = page[start:page.index("</section>", start)]
    assert "這個校系還在收藏裡，導師看不到" in block and "排進志願序" in block
    assert "<form" not in block and 'name="package_file"' not in block
    response = _post(student, first, FAKE_DOCX, "收藏校系.docx")              # 直接打網址也擋
    assert response.status_code == 302 and "uploaded=fail" in response.headers["Location"]
    text = student.get(response.headers["Location"]).get_data(as_text=True)
    assert "沒有上傳成功：這個校系還在收藏裡，導師看不到" in text and "已上傳，導師現在看得到這一份" not in text
    assert _rows(app) == [] and not (tmp_path / "package-uploads").exists()
    # 志願序裡的另一個校系照常能傳，導師看得到
    assert "uploaded=ok" in _post(student, second, FAKE_DOCX, "志願校系.docx").headers["Location"]
    assert "志願校系.docx" in _client(app, "fake-t").get(f"/teacher/students/{student_id}").get_data(as_text=True)


@pytest.mark.parametrize("change", ["favorite", "delete"])
def test_upload_is_hidden_from_staff_after_program_leaves_preferences(tmp_path, change):
    """傳完之後學生把校系移回收藏或拿掉：導師、科主任的頁面與網址都看不到（比照既有備審規則），檔案與學生自己的紀錄都還在。"""
    app = _make_app(tmp_path)
    first, _, student_id = _ids(app)
    student = _client(app, "fake-stu")
    _post(student, first, FAKE_DOCX, "之後移走.docx")
    upload_id = _rows(app)[0][0]
    teacher, chief = _client(app, "fake-t"), _client(app, "fake-chief")
    assert "之後移走.docx" in teacher.get(f"/teacher/students/{student_id}").get_data(as_text=True)
    assert "之後移走.docx" in chief.get(f"/staff/students/{student_id}").get_data(as_text=True)
    _set_target(app, first, favorite=True, delete=change == "delete")
    assert "之後移走.docx" not in teacher.get(f"/teacher/students/{student_id}").get_data(as_text=True)
    assert "之後移走.docx" not in chief.get(f"/staff/students/{student_id}").get_data(as_text=True)
    for tail in ("/view", "/page/1", "/inline", ""):
        assert teacher.get(f"/teacher/students/{student_id}/package-uploads/{upload_id}{tail}").status_code == 404
        assert chief.get(f"/staff/students/{student_id}/package-uploads/{upload_id}{tail}").status_code == 404
    assert len(_rows(app)) == 1                                           # 紀錄與檔案都保留，沒有刪
    own = student.get(f"/student/package-uploads/{upload_id}")
    assert own.status_code == 200 and own.data == FAKE_DOCX               # 本人還是看得到、下載得到
    own.close()
    assert student.get(f"/student/package-uploads/{upload_id}/view").status_code == 200
    if change == "favorite":
        page = student.get(f"/student/targets/{first}").get_data(as_text=True)
        assert "之後移走.docx" in page and "排回志願序後導師就看得到" in page
        _set_target(app, first, favorite=False)                           # 排回志願序，導師又看得到
        assert "之後移走.docx" in teacher.get(f"/teacher/students/{student_id}").get_data(as_text=True)


def _bomb_docx(megabytes):
    """很小、解開卻很大的 Word 檔。僅為測試資料。"""
    import zipfile
    buffer = BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", "<Types/>")
        archive.writestr("word/document.xml", b"<w:t>" + b"0" * (megabytes * 1024 * 1024) + b"</w:t>")
    return buffer.getvalue()


def test_word_that_unpacks_too_big_is_refused(tmp_path):
    app = _make_app(tmp_path)
    first, _, _ = _ids(app)
    student = _client(app, "fake-stu")
    data = _bomb_docx(60)
    assert len(data) < 1024 * 1024                                        # 檔案本身不到 1 MB
    response = _post(student, first, data, "解開很大.docx")
    assert "uploaded=fail" in response.headers["Location"]
    assert "損壞或不完整" in student.get(response.headers["Location"]).get_data(as_text=True)
    assert _rows(app) == []
    with app.app_context():                                               # 實習履歷走同一段檢查
        user = User.query.filter_by(username="fake-stu").one()
        with pytest.raises(internship_uploads.UploadError, match="損壞"):
            internship_uploads.save(user, type("U", (), {"filename": "履歷.docx", "stream": BytesIO(data)})())


def test_too_many_uploads_in_a_short_time_are_refused(tmp_path):
    app = _make_app(tmp_path)
    first, second, _ = _ids(app)
    student = _client(app, "fake-stu")
    for number in range(package_uploads.RATE_COUNT):
        assert "uploaded=ok" in _post(student, first, FAKE_DOCX, f"第{number}份.docx").headers["Location"]
    response = _post(student, second, FAKE_DOCX, "太多了.docx")
    assert "uploaded=fail" in response.headers["Location"]
    assert "請等幾分鐘再傳" in student.get(response.headers["Location"]).get_data(as_text=True)
    assert len(_rows(app)) == package_uploads.RATE_COUNT
    with app.app_context():                                               # 過了 10 分鐘就能再傳
        from datetime import datetime, timedelta, timezone
        for row in LearningProfileOutput.query.filter_by(output_type=package_uploads.OUTPUT_TYPE):
            row.created_at = datetime.now(timezone.utc) - timedelta(minutes=11)
        db.session.commit()
    assert "uploaded=ok" in _post(student, second, FAKE_DOCX, "等過了.docx").headers["Location"]


def test_conversions_run_one_at_a_time(tmp_path, monkeypatch):
    """連續上傳時 Word 轉檔一次只做一份。測試用假的轉檔，不開 Word。"""
    import threading
    import time
    app = _make_app(tmp_path)
    app.config["UPLOAD_PDF_PREVIEW"] = True
    state = {"now": 0, "most": 0, "done": 0}
    lock = threading.Lock()

    def fake_convert(source, target):
        with lock:
            state["now"] += 1
            state["most"] = max(state["most"], state["now"])
        time.sleep(0.05)
        target.write_bytes(FAKE_PDF)
        with lock:
            state["now"] -= 1
            state["done"] += 1
        return True
    monkeypatch.setattr(internship_uploads, "convert_to_pdf", fake_convert)
    first, _, _ = _ids(app)
    student = _client(app, "fake-stu")
    for number in range(4):
        _post(student, first, FAKE_DOCX, f"第{number}份.docx")
    for _ in range(100):
        if state["done"] == 4:
            break
        time.sleep(0.05)
    assert state["done"] == 4 and state["most"] == 1


def test_page_image_is_cached_only_by_the_viewer(tmp_path):
    app = _make_app(tmp_path)
    first, _, student_id = _ids(app)
    student = _client(app, "fake-stu")
    _post(student, first, FAKE_DOCX, "我的備審.docx")
    upload_id, content = _rows(app)[0]
    stem = content["stored"].rsplit(".", 1)[0]
    (tmp_path / "package-uploads" / str(student_id) / f"{stem}.page-01.png").write_bytes(b"\x89PNG\r\n\x1a\nfake")
    for client, url in ((student, f"/student/package-uploads/{upload_id}/page/1"),
                        (_client(app, "fake-t"), f"/teacher/students/{student_id}/package-uploads/{upload_id}/page/1"),
                        (_client(app, "fake-chief"), f"/staff/students/{student_id}/package-uploads/{upload_id}/page/1")):
        response = client.get(url)
        cache = response.headers["Cache-Control"]
        assert response.status_code == 200 and "private" in cache and "public" not in cache, url
        response.close()


def test_resume_upload_still_takes_pdf_and_keeps_its_own_folder(tmp_path):
    """共用程式加了「種類」之後，實習履歷那一邊照舊：收 PDF、放自己的資料夾、要有本人姓名。"""
    app = _make_app(tmp_path)
    with app.app_context():
        student = User.query.filter_by(username="fake-stu").one()
        row = internship_uploads.save(student, type("U", (), {"filename": "履歷.pdf", "stream": BytesIO(FAKE_PDF)})())
        db.session.commit()
        assert row.output_type == "internship_resume_upload" and "program_id" not in row.content_json
        assert internship_uploads.path_of(row).parent.parent.name == "internship-resume-uploads"
        with pytest.raises(internship_uploads.UploadError, match="姓名或學號"):
            internship_uploads.save(student, type("U", (), {"filename": "空白.docx", "stream": BytesIO(FAKE_DOCX)})())
        assert package_uploads.list_for(student) == []
