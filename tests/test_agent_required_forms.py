"""招生 Agent 擷取簡章指定表件（2026-12-12 指導老師：各校簡章附錄要用查的，不是人工一筆一筆打）。

- 擷取簡章時一併抓「指定表件」：名稱、附錄編號、頁碼、誰填、必繳或選繳、下載網址。
- 擷取到的先標「待核准」，學生看不到、也不進匯出；管理員核對簡章後核准才生效。
- Agent 不覆蓋、不刪除既有資料；已經有同名表件就不再加。
AI 一律用假物件，不連線。以下校系、表件皆僅為測試資料。
"""
import copy

from app.extensions import db
from app.models import AdmissionProgram, AdmissionRequiredForm, AuditLog, PublicSource
from app.services import admission_agent_service as agent
from app.services.admission_required_forms import required_forms
from tests.test_admission_agent import admin, app, fake_fetch, login, make_source  # noqa: F401  (app 是 fixture)

FORMS = [
    {"name": "附表三 推薦函", "appendix": "附錄三", "source_page": "第 42 頁", "filled_by": "recommender",
     "is_required": False, "download_url": "https://www.example.edu.tw/forms/rec.docx", "note": "推薦人親簽，限一頁"},
    {"name": "學習歷程自述表", "appendix": "", "source_page": "", "filled_by": "不知道",
     "download_url": "https://evil.example.com/a.docx"},
    {"name": "   "},
    "不是物件",
]
EXTRACTED = {"programs": [
    {"program_code": "999001", "admission_year": 116, "school_name": "測試科技大學", "department_name": "資訊管理系",
     "items": [{"name": "專業成果", "weight": 100, "categories": ["project"]}],
     "eligibility_rules": [], "required_forms": FORMS},
]}


def _extract(app, result=EXTRACTED):
    source_id = make_source(app)
    with app.app_context():
        source = db.session.get(PublicSource, source_id)
        agent.check_source(source, admin(app), fetch=fake_fetch(b"%PDF brochure " + str(id(result)).encode()))
        change = agent.PublicSourceChange.query.order_by(agent.PublicSourceChange.id.desc()).first()
        task = agent.extract_programs(change, admin(app), generate=lambda prompt, schema, files: copy.deepcopy(result))
        db.session.commit()
        return task.result_json


def _program():
    return AdmissionProgram.query.filter_by(program_code="999001", admission_year=116).one()


def test_prompt_and_schema_ask_for_required_forms():
    prompt = agent._extract_prompt(["資訊管理"])
    fields = agent.EXTRACT_SCHEMA["properties"]["programs"]["items"]["properties"]["required_forms"]["items"]["properties"]

    assert "required_forms" in prompt and "指定表件" in prompt and "不要自己拼網址" in prompt
    assert set(fields) == {"name", "appendix", "source_page", "filled_by", "is_required", "download_url", "note"}


def test_extracted_forms_are_saved_as_pending_and_hidden_from_students(app):
    result = _extract(app)

    with app.app_context():
        program = _program()
        rows = program.required_form_rows
        assert result["forms_pending"] == 2 and [row.label for row in rows] == ["附表三 推薦函", "學習歷程自述表"]
        first, second = rows
        assert (first.appendix_ref, first.prospectus_page, first.filled_by, first.is_required) == ("附錄三", 42, "recommender", False)
        assert first.download_url == "https://www.example.edu.tw/forms/rec.docx" and first.note == "推薦人親簽，限一頁"
        assert second.download_url is None            # 不是學校或政府網站的網址不收
        assert second.filled_by == "student" and second.is_required is True   # 看不懂或沒寫：用保守的預設
        assert {row.status for row in rows} == {"pending"} and {row.data_origin for row in rows} == {"agent"}
        assert required_forms(program) is None        # 還沒核准：學生看不到、不進匯出


def test_agent_adds_forms_to_existing_program_without_touching_confirmed_ones(app):
    with app.app_context():
        program = AdmissionProgram(program_code="999001", admission_year=116, school_name="測試科技大學",
                                   department_name="資訊管理系", status="published")
        program.required_form_rows = [AdmissionRequiredForm(label="學習歷程自述表", appendix_ref="人工核對過")]
        db.session.add(program)
        db.session.commit()

    first = _extract(app)
    second = _extract(app, copy.deepcopy(EXTRACTED))   # 同一份簡章再擷取一次

    with app.app_context():
        rows = {row.label: row for row in _program().required_form_rows}
        assert first["forms_pending"] == 1 and second["forms_pending"] == 0     # 同名的不重複加
        assert rows["學習歷程自述表"].appendix_ref == "人工核對過" and rows["學習歷程自述表"].status == "confirmed"
        assert rows["附表三 推薦函"].status == "pending"
        assert [item["label"] for item in required_forms(_program())["items"]] == ["學習歷程自述表"]


def test_admin_confirms_pending_forms_and_students_then_see_them(app):
    _extract(app)
    client = login(app, "admin")
    with app.app_context():
        program_id = _program().id

    page = client.get(f"/admin/programs?open={program_id}").get_data(as_text=True)
    assert "待核准（Agent 擷取）" in page and "附表三 推薦函" in page and "核准這 2 筆指定表件" in page

    response = client.post(f"/admin/programs/{program_id}/required-forms/confirm")

    assert response.status_code == 302
    with app.app_context():
        forms = required_forms(_program())
        assert [item["label"] for item in forms["items"]] == ["附表三 推薦函", "學習歷程自述表"]
        log = AuditLog.query.filter_by(action="program.required_forms.confirm").one()
        assert log.detail_json["labels"] == ["附表三 推薦函", "學習歷程自述表"]


def test_admin_rejects_pending_forms_but_confirmed_ones_stay(app):
    with app.app_context():
        program = AdmissionProgram(program_code="999001", admission_year=116, school_name="測試科技大學",
                                   department_name="資訊管理系", status="published")
        program.required_form_rows = [AdmissionRequiredForm(label="學習歷程自述表")]
        db.session.add(program)
        db.session.commit()
        program_id = program.id
    _extract(app)

    client = login(app, "admin")
    client.post(f"/admin/programs/{program_id}/required-forms/reject")
    again = client.post(f"/admin/programs/{program_id}/required-forms/reject")   # 沒有待核准的再按一次不會出錯

    assert again.status_code == 302
    with app.app_context():
        assert [row.label for row in _program().required_form_rows] == ["學習歷程自述表"]
        assert AuditLog.query.filter_by(action="program.required_forms.reject").count() == 1


def test_only_admin_can_review_forms(app):
    _extract(app)
    with app.app_context():
        program_id = _program().id

    response = app.test_client().post(f"/admin/programs/{program_id}/required-forms/confirm")

    assert response.status_code in (302, 401, 403)
    with app.app_context():
        assert {row.status for row in _program().required_form_rows} == {"pending"}
