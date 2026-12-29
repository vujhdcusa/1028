"""導師、科主任在學生頁直接看作品內容；管理員校系頁和學生端一致（2026-12-28）。"""
import io

import pytest

from app.extensions import db
from app.models import AdmissionProgram, AdmissionRequiredForm, ClassAdvisor, StudentProfile, StudentTarget, User
from app.services import admission_agent_service, admission_channel_agents, internship_resume_draft as drafts, work_viewer


@pytest.fixture()
def people(tmp_path):
    from app import create_app
    app = create_app({"TESTING": True, "SECRET_KEY": "t", "SQLALCHEMY_DATABASE_URI": "sqlite://",
                      "UPLOAD_FOLDER": str(tmp_path / "up"), "UPKEEP_FOLDER": str(tmp_path / "keep"),
                      "WTF_CSRF_ENABLED": False})
    with app.app_context():
        db.create_all()
        def user(name, role, title=None):
            row = User(username=name, display_name=name, role=role, job_title=title, password_hash="x")
            db.session.add(row)
            db.session.flush()
            return row
        ids = {key: user(key, *rest).id for key, *rest in (
            ("s4", "student"), ("s5", "student"), ("t1", "teacher"), ("t2", "teacher"), ("chief", "staff", "主任"),
            ("aide", "staff", "科助"), ("boss", "admin"))}
        from app.services.journey_service import academic_year_of
        from datetime import date
        year = academic_year_of(date.today())
        for key, grade in (("s4", 4), ("s5", 3)):
            db.session.add(StudentProfile(user_id=ids[key], student_no=key, class_name="資管科四甲", admission_year=year - grade + 1))
        db.session.add(ClassAdvisor(teacher_id=ids["t1"], class_name="資管科四甲", school_year=year))
        program = AdmissionProgram(program_code="X1", school_name="測試科大", department_name="資管系", admission_year=115,
                                   admission_category="進修部單獨招生", status="published", source_url="https://example.edu.tw/a.pdf")
        db.session.add(program)
        db.session.flush()
        ids["program"] = program.id
        for key in ("s4", "s5"):
            db.session.add(StudentTarget(student_id=ids[key], rule_version_id=program.id, is_favorite=False))
        db.session.commit()
    def client(key):
        c = app.test_client()
        with c.session_transaction() as session:
            session["user_id"] = ids[key]
        return c
    return app, ids, client


def _save_resume(ids, key, private=False):
    student = db.session.get(User, ids[key])
    drafts.save(student, drafts.empty(), {"credentials": [], "experiences": [{"id": "已刪掉的", "section": "study"}],
                                          "texts": {"family": "我家住在內湖"}, "bio_mode": "guided"}, private=private)
    db.session.commit()


def test_teacher_and_chief_see_content_directly(people):
    app, ids, client = people
    with app.app_context():
        _save_resume(ids, "s4")
    for who, base in (("t1", "/teacher"), ("chief", "/staff")):
        page = client(who).get(f"{base}/students/{ids['s4']}").get_data(as_text=True)
        assert "data-student-works" in page and f"{base}/students/{ids['s4']}/works/portfolio?program={ids['program']}" in page
        paper = client(who).get(f"{base}/students/{ids['s4']}/works/portfolio?program={ids['program']}")
        assert paper.status_code == 200 and "pv-cover" in paper.get_data(as_text=True)
        assert "新增建議" not in paper.get_data(as_text=True) and "前往撰寫" not in paper.get_data(as_text=True)
        # 存檔裡有已刪掉的經歷也要打得開（12-28 實際踩到：存檔格式少了內容，整頁出錯）
        resume = client(who).get(f"{base}/students/{ids['s4']}/works/resume")
        assert resume.status_code == 200 and "我家住在內湖" in resume.get_data(as_text=True)


def test_viewer_keeps_existing_permissions(people):
    app, ids, client = people
    with app.app_context():
        _save_resume(ids, "s5")
    url = f"/students/{ids['s4']}/works/"
    assert client("aide").get("/staff" + url + "resume").status_code == 403
    assert client("t2").get("/teacher" + url + "resume").status_code == 403
    assert client("s5").get("/teacher" + url + "resume").status_code in (302, 403)
    assert client("t1").get("/teacher" + url + "portfolio?program=999").status_code == 404
    assert client("t1").get("/teacher" + url + "upload?upload=999").status_code == 404
    assert client("t1").get("/teacher" + url + "other").status_code == 404
    early = client("t1").get(f"/teacher/students/{ids['s5']}/works/resume").get_data(as_text=True)
    assert "我家住在內湖" not in early and "專四" in early
    photo = f"/student/autobiography-images/{ids['s4']}/{'a' * 32}"
    assert client("aide").get(photo).status_code == 403 and client("chief").get(photo).status_code == 404


def test_private_resume_is_explained_not_called_missing(people):
    app, ids, _ = people
    with app.app_context():
        _save_resume(ids, "s4", private=True)
        group = {row["key"]: row for row in work_viewer.groups(db.session.get(User, ids["s4"]))}["resume"]
        assert not group["items"] and "專五" in group["note"]


def test_pdf_becomes_page_images(people):
    app, _, _ = people
    from PIL import Image
    buffer = io.BytesIO()
    Image.new("RGB", (300, 400), "white").save(buffer, "PDF", save_all=True, append_images=[Image.new("RGB", (300, 400), "red")])
    pages, total = work_viewer._images(buffer.getvalue())
    assert len(pages) == total == 2 and all(page.startswith("data:image/webp;base64,") for page in pages)


def test_admin_sees_what_student_sees_and_pending_forms(people):
    app, ids, client = people
    with app.app_context():
        db.session.add(AdmissionRequiredForm(rule_version_id=ids["program"], label="讀書計畫表", status="pending",
                                             filled_by="student", kind="portfolio", download_url="https://example.edu.tw/a.pdf", form_pages="9"))
        other = AdmissionProgram(program_code="X2", school_name="別的科大", department_name="企管系", admission_year=115,
                                 admission_category="進修部單獨招生", status="published")
        db.session.add(other)
        db.session.flush()
        db.session.add(AdmissionRequiredForm(rule_version_id=other.id, label="自傳", status="pending", filled_by="student", kind="portfolio"))
        db.session.commit()
    boss = client("boss")
    page = boss.get("/admin/programs?year=115").get_data(as_text=True)
    assert "data-program-student-view" in page and "報名限制" in page and "（1 張表）" in page
    word = boss.get(f"/admin/programs/{ids['program']}/word-templates").get_data(as_text=True)
    assert "有 1 張表等你核准" in word and "沒有要學生自己填的指定表件" not in word
    agent = boss.get("/admin/agent?year=115").get_data(as_text=True)
    assert "讀書計畫表" in agent and "核准這一所" in agent
    boss.post("/admin/agent/channels/night/approve", data={"year": "115", "what": "forms", "school": "測試科大"})
    with app.app_context():
        assert {row.label: row.status for row in AdmissionRequiredForm.query} == {"讀書計畫表": "confirmed", "自傳": "pending"}
        assert admission_channel_agents.forms_by_school(115)[0]["school"] == "別的科大"      # 還沒核准的排前面


def test_program_button_hidden_without_forms(people):
    _, _, client = people
    assert "學校 Word 表的範本" not in client("boss").get("/admin/programs?year=115").get_data(as_text=True)


def test_database_error_is_shown_in_plain_chinese():
    text = admission_agent_service.readable_error("執行中斷：(sqlite3.OperationalError) database is locked [SQL: UPDATE agent_tasks]")
    assert "sqlite3" not in text and "再按一次" in text


def test_blank_word_form_opens_in_the_page_without_downloading(people, monkeypatch):
    """12-28 使用者：學校的 Word 空白表要直接在網頁上看，不要先下載。"""
    from docx import Document

    from app.services import package_zip
    app, ids, client = people
    word, buffer = Document(), io.BytesIO()
    word.add_paragraph("讀書計畫表　姓名")
    word.save(buffer)
    monkeypatch.setattr(package_zip, "fetch_url", lambda url: (buffer.getvalue(), ""))
    with app.app_context():
        row = AdmissionRequiredForm(rule_version_id=ids["program"], label="讀書計畫表", status="pending", filled_by="student",
                                    kind="portfolio", download_url="https://example.edu.tw/a.docx")
        db.session.add(row)
        db.session.commit()
        number = row.id
    page = client("boss").get(f"/admin/required-forms/{number}/view")
    assert page.status_code == 200 and "Content-Disposition" not in page.headers and "讀書計畫表　姓名" in page.get_data(as_text=True)
    assert client("s4").get(f"/admin/required-forms/{number}/view").status_code == 403
    public = f"/targets/{ids['program']}/blank-forms/1"
    assert client("s4").get(public).status_code == 404          # 還沒核准，學生看不到
    with app.app_context():
        db.session.get(AdmissionRequiredForm, number).status = "confirmed"
        db.session.commit()
    assert "讀書計畫表　姓名" in client("s4").get(public).get_data(as_text=True)
    assert app.test_client().get(public).status_code in (302, 401)


def test_broken_pdf_shows_a_message_instead_of_an_error_page(people):
    from app.services import work_viewer
    app, _, _ = people
    with app.app_context():
        assert work_viewer._pages(b"%PDF-1.4 broken %%EOF") == {"state": "html", "html": None}


def test_word_that_cannot_convert_is_not_retried_on_every_refresh(people, monkeypatch, tmp_path):
    """12-28 審查：轉不了的 Word 每 5 秒重新整理就再開一次 Word，畫面永遠停在「轉檔中」。"""
    import time

    from app.services import internship_uploads, work_viewer
    app, _, _ = people
    calls = []
    monkeypatch.setattr(internship_uploads, "convert_to_pdf", lambda source, target: calls.append(1))
    app.config["UPLOAD_PDF_PREVIEW"] = True
    with app.app_context():
        assert work_viewer._word(tmp_path, "x", b"not a word", "doc")["state"] == "converting"
        for _ in range(50):
            if not internship_uploads._converting:
                break
            time.sleep(0.05)
        assert work_viewer._word(tmp_path, "x", b"not a word", "doc")["state"] == "html" and len(calls) == 1


def test_admin_approves_one_school_at_a_time(people):
    """12-28 使用者：「系統管理員我找不到這個按鈕」。"""
    app, ids, client = people
    with app.app_context():
        program = db.session.get(AdmissionProgram, ids["program"])
        school, year, channel = program.school_name, program.admission_year, __import__(
            "app.services.admission_forms_agent", fromlist=["channel_of"]).channel_of(program)
        db.session.add(AdmissionRequiredForm(rule_version_id=program.id, label="讀書計畫表", status="pending", filled_by="student", kind="portfolio"))
        newer = AdmissionProgram(program_code="NEWER", admission_year=year + 1, school_name="明年大學", department_name="資管系", status="published")
        newer.required_form_rows.append(AdmissionRequiredForm(label="已核准的表", status="confirmed", filled_by="student", kind="portfolio"))
        db.session.add(newer)       # 比較新的學年度都核准了：預設要打開還有待核准的那一年
        db.session.commit()
    boss = client("boss")
    assert "核准附錄表件" in boss.get("/admin/programs").get_data(as_text=True)
    page = boss.get("/admin/school-forms").get_data(as_text=True)
    assert school in page and "讀書計畫表" in page and "data-approve" in page
    data = {"year": year, "school": school, "channel": channel}

    def status():
        with app.app_context():
            return [row.status for row in AdmissionRequiredForm.query.filter_by(rule_version_id=ids["program"])]
    assert "學生現在看得到" in boss.post("/admin/school-forms/confirm", data=data, follow_redirects=True).get_data(as_text=True)
    assert status() == ["confirmed"]
    boss.post("/admin/school-forms/undo", data=data)
    assert status() == ["pending"]
    boss.post("/admin/school-forms/reject", data=data)
    assert status() == []
    assert client("s4").get("/admin/school-forms").status_code == 403
    assert client("s4").post("/admin/school-forms/confirm", data=data).status_code == 403
