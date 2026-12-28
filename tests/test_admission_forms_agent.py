"""各校指定表件 Agent（2026-12-12 指導老師：各校附錄要用 Agent 去找；12-13 使用者：先用 115 建底，之後同一套流程抓新學年度）。

AI、連線一律用假物件。以下學校、簡章、表件皆僅為測試資料。
"""
import io

import pypdfium2 as pdfium
import pytest

from app.extensions import db
from app.models import AdmissionProgram, AdmissionRequiredForm, AgentTask, AuditLog
from app.services import admission_form_rules as rules
from app.services import admission_forms_agent as forms
from app.services import package_zip
from app.services.admission_required_forms import required_documents, required_forms
from tests.test_admission_agent import admin, app  # noqa: F401  (app 是 fixture)

PAGES = [
    "測試科技大學 115 學年度招生簡章 目錄 附表一 學習計畫書........12 附表二 成績複查申請表........13 "
    "附表三........14 附表四........15",
    "資訊管理系 書面審查 100% 應繳：學習計畫書（附表一）、個人資料表（請至本系網站 https://im.test.edu.tw 下載）",
    "附表一\n學習計畫書\n姓名：______\n一、報考動機",
    "附表二 成績複查申請表\n姓名：______",
]
RAW = [
    {"name": "學習計畫書", "appendix": "附表一", "kind": "portfolio", "applies_to": [1], "filled_by": "student",
     "is_required": True, "printed_in_brochure": True, "form_start_page": 1, "form_end_page": 1, "rule_page": 2},
    {"name": "個人資料表", "appendix": "", "kind": "portfolio", "applies_to": [1], "filled_by": "student",
     "is_required": True, "printed_in_brochure": False, "rule_page": 2},
    {"name": "成績複查申請表", "appendix": "附表二", "kind": "admin", "applies_to": [1], "filled_by": "student",
     "is_required": False, "printed_in_brochure": True, "form_start_page": 4, "form_end_page": 4},
    {"name": "社團經歷總表", "appendix": "", "kind": "portfolio", "applies_to": [1], "filled_by": "student",
     "is_required": True, "printed_in_brochure": False},
]
BROCHURE = "https://exam.test.edu.tw/115.pdf"
SITE = {
    "https://im.test.edu.tw": b'<a href="/news">\xe6\x8b\x9b\xe7\x94\x9f\xe5\x85\xac\xe5\x91\x8a</a>',
    "https://im.test.edu.tw/news": '<a href="/files/a.docx">個人資料表</a>'.encode(),
    "https://im.test.edu.tw/files/a.docx": b"PK\x03\x04 blank form",
}


def _fetch(url):
    if url == BROCHURE:
        return b"%PDF-fake", "application/pdf"
    if url in SITE:
        return SITE[url], "text/html"
    raise OSError("連不上")


def _program(year=115, code="T-IM", url=BROCHURE):
    program = AdmissionProgram(program_code=code, admission_year=year, school_name="測試科技大學", department_name="資訊管理系",
                               admission_category="日間部申請入學", status="published", source_url=url)
    db.session.add(program)
    db.session.commit()
    return program


def _run(user, year=115, raw=RAW, fetch=_fetch):
    task = AgentTask(task_type=forms.TASK_TYPE, requester_id=user.id, target_type="admission_year", target_id=year,
                     status="running")
    db.session.add(task)
    db.session.commit()
    return forms.collect(task, year, fetch=fetch, generate=lambda prompt, schema: {"forms": raw}).result_json


@pytest.fixture(autouse=True)
def fake_pdf(monkeypatch):
    monkeypatch.setattr(forms, "_pdf_pages", lambda content: PAGES)


def test_agent_reads_brochure_checks_the_original_and_finds_the_missing_form_on_the_school_site(app):
    user = admin(app)
    with app.app_context():
        AdmissionProgram.query.delete()
        program = _program()
        result = _run(user)
        rows = {row.label: row for row in program.required_form_rows}

        assert set(rows) == {"學習計畫書", "個人資料表", "成績複查申請表"}     # 原文沒有的「社團經歷總表」不收
        assert any("社團經歷總表" in reason for reason in result["brochures"][0]["dropped"])
        plan = rows["學習計畫書"]
        assert (plan.form_pages, plan.prospectus_page, plan.download_url) == ("3", 2, BROCHURE)   # AI 說第 1 頁（目錄），以原文第 3 頁為準
        online = rows["個人資料表"]
        assert online.form_pages is None and online.download_url == "https://im.test.edu.tw/files/a.docx"
        assert online.official_page_url == "https://im.test.edu.tw/news"
        assert rows["成績複查申請表"].kind == "admin"
        assert {row.status for row in rows.values()} == {"pending"}
        assert required_forms(program) is None      # 還沒核准，學生看不到


def test_confirmed_portfolio_forms_reach_students_but_administrative_ones_do_not(app):
    user = admin(app)
    with app.app_context():
        AdmissionProgram.query.delete()
        program = _program()
        _run(user)
        for row in program.required_form_rows:
            row.status = "confirmed"
        db.session.commit()
        items = required_forms(program)["items"]

        assert [item["label"] for item in items] == ["學習計畫書", "個人資料表"]
        assert items[0]["url"] == BROCHURE + "#page=3"


def test_running_again_adds_nothing_and_keeps_confirmed_rows(app):
    user = admin(app)
    with app.app_context():
        AdmissionProgram.query.delete()
        program = _program()
        program.required_form_rows = [AdmissionRequiredForm(label="附表一 學習計畫書", note="人工核對過")]
        db.session.commit()
        assert _run(user)["brochures"][0]["added"] == 2
        assert _run(user)["brochures"][0]["added"] == 0
        assert [row.note for row in program.required_form_rows if "學習計畫書" in row.label] == ["人工核對過"]


def test_schools_without_forms_or_unreadable_are_listed_not_hidden(app):
    user = admin(app)
    with app.app_context():
        AdmissionProgram.query.delete()
        _program()
        _program(code="T-DEAD", url="https://exam.test.edu.tw/dead.pdf")
        rows = {row["url"]: row for row in _run(user, raw=[])["brochures"]}

        assert rows[BROCHURE]["status"] == "none"
        assert rows["https://exam.test.edu.tw/dead.pdf"]["status"] == "unreadable"
        assert "連不上" in rows["https://exam.test.edu.tw/dead.pdf"]["reason"]


def test_new_year_uses_the_same_flow_and_shows_what_changed(app):
    user = admin(app)
    with app.app_context():
        AdmissionProgram.query.delete()
        old, new = _program(115), _program(116)
        _run(user, 115)
        _run(user, 116, raw=RAW[:1])

        assert len(old.required_form_rows) == 3 and len(new.required_form_rows) == 1     # 舊學年度沒有被改
        assert forms.compare(116) == [{"program": "測試科技大學 資訊管理系", "added": [], "removed": ["個人資料表"], "moved": []}]


def test_cloud_drive_files_only_count_when_an_official_page_links_to_them():
    drive = "https://drive.google.com/file/d/abc/view"

    assert forms.trusted_url(drive, "https://recruit.test.edu.tw/115")
    assert not forms.trusted_url(drive) and not forms.trusted_url(drive, "https://evil.example.com")
    assert not forms.trusted_url("https://evil.example.com/a.pdf", "https://recruit.test.edu.tw/115")


def test_package_only_takes_the_blank_form_pages_out_of_the_brochure():
    source, output = pdfium.PdfDocument.new(), io.BytesIO()
    for width in (100, 200, 300, 400):
        source.new_page(width, 500)
    source.save(output)
    extension, content = package_zip._school_form(
        {"url": BROCHURE + "#page=2", "form_pages": "2-3"}, lambda url: (output.getvalue(), "application/pdf"))

    assert extension == "pdf"
    assert [page.get_width() for page in pdfium.PdfDocument(content)] == [200, 300]


def test_admin_page_starts_the_agent_and_lists_results(app, monkeypatch):
    user = admin(app)
    started = []
    monkeypatch.setattr("app.routes.admin.ai_gateway_ready", lambda *a: True)
    monkeypatch.setattr(forms, "start", lambda requester, year, channel=None: started.append((year, channel)) or True)
    with app.app_context():
        AdmissionProgram.query.delete()
        _program()
        _program(code="T-DEAD", url="https://exam.test.edu.tw/dead.pdf")
        _run(user)
    client = app.test_client()
    client.post("/login", data={"username": "admin", "password": "pw"})
    page = client.get("/admin/agent?forms_year=115").get_data(as_text=True)

    assert "各校指定表件" in page and "學習計畫書" in page and "連不上" in page
    assert client.post("/admin/agent/forms", data={"year": "115"}).status_code == 302
    assert client.post("/admin/agent/forms", data={"year": "115", "channel": "day"}).status_code == 302
    assert client.post("/admin/agent/forms", data={"year": "99"}).status_code == 302
    assert started == [(115, None), (115, "day")]       # 可以全部跑，也可以只跑一個管道


def test_title_matching_survives_compatibility_characters_short_names_and_school_abbreviations():
    programs = [AdmissionProgram(program_code="T-IM", school_name="測試大學", department_name="資訊管理學系")]
    pages = ["資訊管理學系 應繳資料：備審基本資料表及自傳（格式見附表八）\n附件：寒轉資管系備審基本資料表",
             "企業管理學系備審基本資料表\n姓名", "資訊管理學系備審基本資料表\n姓名",
             "附表八\n自傳\n姓名", "書\u2faf審查資料表\n考生姓名"]     # 第 5 頁是 PDF 的相容字「面」

    def check(name, **raw):
        return forms.check_form({"name": name, "kind": "portfolio", "printed_in_brochure": True, **raw}, pages, programs)[0]

    assert check("寒轉資管系備審基本資料表", applies_to=[1])["printed"] == (3, 3)
    assert check("自傳", applies_to=[])["printed"] == (4, 4)            # AI 漏填適用科系：標題沒指名哪一系，算全校共用
    assert check("書面審查資料表", applies_to=[1])["printed"] == (5, 5)


def test_one_bad_ai_answer_does_not_stop_the_other_schools(app):
    user = admin(app)
    with app.app_context():
        AdmissionProgram.query.delete()
        _program()
        task = AgentTask(task_type=forms.TASK_TYPE, requester_id=user.id, target_type="admission_year", target_id=115, status="running")
        db.session.add(task)
        db.session.commit()

        def broken(prompt, schema):
            raise ValueError("回傳內容不是 JSON")
        result = forms.collect(task, 115, fetch=_fetch, generate=broken)

        assert result.status == "succeeded" and result.result_json["brochures"][0]["status"] == "unreadable"


def test_forms_are_attached_to_the_department_the_original_names():
    """AI 會把表歸錯科系：聯合簡章看志願代碼、表上印了系名就看系名。"""
    programs = [AdmissionProgram(program_code="208003", school_name="測試大學", department_name="資訊管理系（臺北校區）"),
                AdmissionProgram(program_code="209009", school_name="測試大學", department_name="創意設計系")]
    pages = ["會計資訊系 志願代碼 207016 歷年成績單\n資訊管理系 志願代碼 208003 「自我推薦摘要表」請至網站下載",
             "音樂學系作品著作權切結書\n姓名"]

    def check(name, **raw):
        return forms.check_form({"name": name, "kind": "portfolio", "applies_to": [2], **raw}, pages, programs)

    assert check("自我推薦摘要表", rule_page=1)[0]["applies_to"] == [1]
    assert check("作品著作權切結書", printed_in_brochure=True, form_start_page=2)[0] is None


def test_a_form_the_ai_overlooked_is_asked_again_and_documents_are_listed_separately(app):
    user = admin(app)
    with app.app_context():
        AdmissionProgram.query.delete()
        program = _program()
        task = AgentTask(task_type=forms.TASK_TYPE, requester_id=user.id, target_type="admission_year", target_id=115, status="running")
        db.session.add(task)
        db.session.commit()
        prompts = []
        transcript = {"name": "個人資料", "kind": "document", "applies_to": [1], "filled_by": "student", "is_required": True,
                      "printed_in_brochure": False, "rule_page": 2}

        def generate(prompt, schema):
            prompts.append(prompt)
            return {"forms": [RAW[0], transcript] if len(prompts) == 1 else [RAW[1]]}     # 第一次漏了「個人資料表」
        forms.collect(task, 115, fetch=_fetch, generate=generate)
        rows = {row.label: row for row in program.required_form_rows}

        assert len(prompts) == 2 and "第 2 頁】" in prompts[1] and "第 4 頁】" not in prompts[1]   # 只給漏看的那一頁
        assert rows["個人資料表"].kind == "portfolio" and rows["個人資料"].kind == "document"
        for row in program.required_form_rows:
            row.status = "confirmed"
        db.session.commit()
        assert [item["label"] for item in required_forms(program)["items"]] == ["學習計畫書", "個人資料表"]
        assert [item["label"] for item in required_documents(program)] == ["個人資料"]


def test_ai_cannot_put_an_administrative_form_into_the_portfolio():
    programs = [AdmissionProgram(program_code="T", school_name="測試大學", department_name="資訊管理系")]
    form, _ = forms.check_form({"name": "報名資格審查表", "kind": "portfolio", "applies_to": [1], "printed_in_brochure": True},
                               ["報名資格審查表\n姓名"], programs)
    assert form["kind"] == "admin"


def test_a_form_required_only_by_another_department_is_not_collected():
    programs = [AdmissionProgram(program_code="T-LIS", school_name="測試大學", department_name="圖書資訊學系")]
    pages = ["圖書資訊學系 招生名額 2 繳交資料：自傳", "電機工程學系 招生名額 8 繳交資料：個人資料表（詳見電機系網頁）"]
    form, reason = forms.check_form({"name": "個人資料表", "kind": "portfolio", "applies_to": [1], "rule_page": 2}, pages, programs)
    assert form is None and "不是系統裡這幾個科系要交的" in reason


def test_forms_filled_online_or_not_asked_by_the_department_are_not_collected():
    programs = [AdmissionProgram(program_code="T-CS", school_name="測試大學", department_name="資訊工程學系")]
    pages = ["推薦函（依報考學系規定繳交）。線上填寫「生成式AI使用聲明」。", "資訊工程學系 招生名額 2 自傳與讀書計畫",
             "歷史學系 招生名額 3 推薦函兩封", "推薦函\n姓名", "生成式AI使用聲明\n姓名"]

    def check(name, page):
        return forms.check_form({"name": name, "kind": "portfolio", "applies_to": [1], "printed_in_brochure": True,
                                 "form_start_page": page}, pages, programs)
    assert check("推薦函", 4)[0] is None
    assert "線上填寫" in check("生成式 AI 使用聲明", 5)[1]
    pages[1] += " 推薦函一封"
    assert check("推薦函", 4)[0]["printed"] == (4, 4)


def test_a_document_without_a_blank_form_is_not_mistaken_for_a_form():
    programs = [AdmissionProgram(program_code="T", school_name="測試大學", department_name="資訊管理系")]
    pages = ["資訊管理系 招生名額 2 必繳：讀書計畫、自我推薦摘要表（表A）"]

    def kind(name):
        return forms.check_form({"name": name, "kind": "portfolio", "applies_to": [1], "rule_page": 1}, pages, programs)[0]["kind"]
    assert kind("讀書計畫") == "document" and kind("自我推薦摘要表（表A）") == "portfolio"


# ---------- 2026-12-28 逐本對簡章核對後補的規則 ----------

RULE_PAGES = [
    "目錄 附表二 自傳及簡歷表........4 附表三 成績複查申請表........6 附表四........7 附表五........8",
    "土木工程系 招生名額 60 名 書面審查資料（100%）必繳 1.歷年成績單 2.自傳及簡歷",
    "電機工程系 招生名額 30 名 書面審查資料（100%）必繳 1.歷年成績單 2.自傳及簡歷（參考附表二）",
    "附表二\n自傳及簡歷表\n姓名：____\n格式不拘，僅供參考",
    "自傳及簡歷表\n（續 1）\n姓名：____",
    "附表三\n成績複查申請表\n姓名：____",
]


def _named(department):
    return AdmissionProgram(program_code=department, admission_year=115, school_name="測試科技大學", department_name=department)


def test_rule_page_is_the_departments_own_page_not_the_contents_or_the_blank_form():
    programs = [_named("土木工程系"), _named("電機工程系")]
    form, _ = forms.check_form({"name": "自傳及簡歷表", "appendix": "附表二", "kind": "portfolio", "printed_in_brochure": True,
                                "applies_to": [1, 2], "form_start_page": 4, "form_end_page": 4, "rule_page": 1}, RULE_PAGES, programs)
    assert form["printed"] == (4, 5)                    # 印「續 1」的那頁也是同一張；下一張附表不算
    assert form["mark"] == rules.REFERENCE
    assert [rules.rule_page(form, RULE_PAGES, program) for program in programs] == [2, 3]


def test_appendix_mentioned_only_by_number_is_asked_again():
    pages = ["報名應繳：書面審查資料（附表 7）", "附表七\n基本資料\n姓名：____", "附表八\n退費申請表\n姓名：____", "退費請填附表八"]
    assert rules.unnamed_pages([], pages) == {1, 2}
    assert rules.unnamed_pages([{"appendix": "附表7"}], pages) == set()


def test_invisible_characters_and_handwriting():
    assert rules.clean_name("書面審查資料\x02特殊表現項目填寫表") == "書面審查資料-特殊表現項目填寫表"
    pages = ["自傳須由考生親自書寫，格式見附表三", "附表三\n自傳\n姓名：____"]
    assert rules.marks({"core": "自傳", "printed": (2, 2), "appendix": "附表三"}, pages) == rules.HANDWRITTEN


def test_running_again_corrects_pending_rows_but_never_brings_back_rejected_ones(app):
    with app.app_context():
        user, program = admin(app), _program()
        _run(user)
        row = next(row for row in program.required_form_rows if row.label.startswith("學習計畫書"))
        row.prospectus_page = 1
        gone = next(row for row in program.required_form_rows if row.label.startswith("個人資料表"))
        db.session.add(AuditLog(action="program.required_forms.reject", target_type="admission_program", target_id=program.id,
                                detail_json={"labels": [gone.label]}))
        program.required_form_rows.remove(gone)
        db.session.commit()
        _run(user)
        assert row.prospectus_page == 2
        assert not [row for row in program.required_form_rows if row.label.startswith("個人資料表")]
        row.status, row.prospectus_page = "confirmed", 9        # 核准過的不動
        db.session.commit()
        _run(user)
        assert row.prospectus_page == 9


def test_old_edition_on_the_school_site_is_pointed_out():
    import zipfile
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("word/document.xml", "<w:t>113</w:t><w:t>學年度個人資料表</w:t>")
    assert "113 學年度版" in forms._old_edition("https://a.edu.tw/x.docx", 115, lambda url: (buffer.getvalue(), ""))
    assert forms._old_edition("https://a.edu.tw/x.docx", 113, lambda url: (buffer.getvalue(), "")) == ""


def test_heading_number_does_not_swallow_the_next_words():
    """12-28 審查：「附件1 115學年度」被讀成附件 1115，整次工作會中斷；「附錄四 二技」被讀成 0，會對到別張表。"""
    from app.services import admission_form_rules as rules
    assert rules.heading("附件1 115學年度考生自傳表") == ("件", 1)
    assert rules.heading("附錄115學年度行事曆") is None
    assert rules.heading("附錄四 二技部推薦新生") == ("錄", 4)
    assert rules.heading("附件一 一般生自傳表") == ("件", 1)


def test_neighbour_form_note_is_not_copied():
    from app.services import admission_form_rules as rules
    pages = ["應繳資料：附件一自傳表（必繳）、附件二作品說明表（僅供參考）", "附件一\n自傳表\n姓名", "附件二\n作品說明表\n姓名"]
    assert rules.marks({"printed": (2, 2), "core": "自傳表", "appendix": "附件一"}, pages) == ""
    assert rules.marks({"printed": (3, 3), "core": "作品說明表", "appendix": "附件二"}, pages) == rules.REFERENCE
