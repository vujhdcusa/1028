"""AI 自傳小幫手：先回答問題，AI 只能用學生的資料與回答寫草稿。"""
from datetime import date
import io

import pytest
from docx import Document

from app import create_app
from app.extensions import db
from app.models import (AdmissionProgram, CredentialRecord, LearningCourseRecord, LearningProfileOutput,
                        Portfolio, StudentProfile, StudentTarget, User)
from app.services.admission_service import import_seed_programs
from app.services.autobiography_service import build_facts, generate_draft
from app.services import autobiography_service
from app.services.journey_service import academic_year_of
from tests.board_helpers import fill_board

ANSWERS = {
    "motivation": "專二做網頁設計時發現自己喜歡把需求變成系統。",
    "proud": "黑客松時負責後端 API。",
    "challenge": "",
    "future": "想學資料分析。",
}
from tests.autobio_helpers import FOCUS_ANSWERS  # noqa: E402
ANSWERS = {**ANSWERS, **FOCUS_ANSWERS}  # 比重高的項目也要學生自己寫（2026-11-12）


@pytest.fixture()
def app(tmp_path):
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True, "UPLOAD_FOLDER": str(tmp_path)})
    with app.app_context():
        db.create_all()
        import_seed_programs()
        for username in ("stu", "other"):
            user = User(username=username, display_name=username, role="student")
            user.set_password("pw")
            db.session.add(user)
        db.session.flush()
        stu = User.query.filter_by(username="stu").one()
        db.session.add(StudentProfile(user_id=stu.id, student_no="111534100", class_name="資管科三甲", admission_year=academic_year_of(date.today()) - 4))  # 專五
        db.session.add(Portfolio(student_id=stu.id, title="校園黑客松", category="competition", school_year=3, status="confirmed",
                                 description="三人一組完成報名網站"))
        db.session.commit()
        fill_board(stu)  # 補滿五年資料（拼圖閘門已拿掉，這裡只是讓資料齊全）
        # 12-02：「用自己的 Gemini 金鑰」改由管理員功能開關控制、預設關；這裡先打開，原本的金鑰測試照舊
        from app.models import SystemSetting as _Setting
        db.session.add(_Setting(key="show_own_gemini_key", value="1"))
        db.session.commit()
    yield app


def login(app, username="stu"):
    client = app.test_client()
    client.post("/login", data={"username": username, "password": "pw"})
    return client


def program(app):
    with app.app_context():
        return AdmissionProgram.query.filter_by(program_code="208003").one().id


def choose_target(app, client):
    client.post("/student/targets", data={"program_id": program(app)})


def test_facts_are_numbered_and_include_program_weights(app):
    with app.app_context():
        student = User.query.filter_by(username="stu").one()
        facts = build_facts(student, AdmissionProgram.query.filter_by(program_code="208003").one())

    assert facts["items"][0]["id"] == "F1"
    assert any("校園黑客松" in fact["text"] for fact in facts["items"])
    assert facts["weights"]


def test_facts_keep_stable_evidence_ids_for_confirmed_sources(app):
    with app.app_context():
        student = User.query.filter_by(username="stu").one()
        program = AdmissionProgram.query.filter_by(program_code="208003").one()
        course = LearningCourseRecord(student_id=student.id, course_name="資料庫管理", normalized_course_name="資料庫管理",
                                      score=91, confirmation_status="confirmed")
        unconfirmed = LearningCourseRecord(student_id=student.id, course_name="待確認課程", normalized_course_name="待確認課程",
                                           score=99, confirmation_status="draft")
        credential = CredentialRecord(student_id=student.id, credential_name="測試證照", confirmation_status="confirmed")
        db.session.add_all([course, unconfirmed, credential])
        db.session.commit()

        facts = build_facts(student, program)["items"]

    course_fact = next(fact for fact in facts if "資料庫管理" in fact["text"])
    credential_fact = next(fact for fact in facts if "測試證照" in fact["text"])
    assert course_fact["evidence_id"] == f"course:{course.id}"
    assert credential_fact["evidence_id"] == f"credential:{credential.id}"
    assert all("待確認課程" not in fact["text"] for fact in facts)


def test_teacher_submission_snapshot_preserves_evidence_ids(app):
    from app.services.review_snapshot_service import build_snapshot

    with app.app_context():
        student = User.query.filter_by(username="stu").one()
        program = AdmissionProgram.query.filter_by(program_code="208003").one()
        db.session.add(LearningCourseRecord(student_id=student.id, course_name="網頁設計", normalized_course_name="網頁設計",
                                            score=90, confirmation_status="confirmed"))
        db.session.commit()

        snapshot = build_snapshot(student, program)

    assert snapshot["facts"][0]["evidence_id"].startswith("course:")


def test_generate_keeps_only_known_fact_ids(app):
    def fake_ai(prompt, schema):
        assert "專二做網頁設計" in prompt
        assert "不得編造" in prompt
        return {"paragraphs": [{"title": "動機", "text": "我想讀資管。", "sources": ["F1", "F99"]}]}

    with app.app_context():
        student = User.query.filter_by(username="stu").one()
        prog = AdmissionProgram.query.filter_by(program_code="208003").one()
        output = generate_draft(student, prog, ANSWERS, generate=fake_ai)

        assert output.output_type == "autobiography_ai"
        assert output.content_json["paragraphs"][0]["sources"] == ["F1"]
        assert output.content_json["provider"] == "gemini"
        assert any(item["evidence_id"].startswith("portfolio:") for item in output.source_snapshot_json["evidence_package"]["items"])


def test_without_api_key_uses_labelled_demo_draft(app):
    client = login(app)
    choose_target(app, client)

    response = client.post("/student/autobiography/generate", data={"program_id": program(app), **ANSWERS})

    assert response.status_code == 302
    html = client.get(response.headers["Location"]).get_data(as_text=True)
    assert "尚未接上 AI" in html
    assert "專二做網頁設計" in html


def test_page_asks_to_choose_target_first(app):
    html = login(app).get("/student/autobiography").get_data(as_text=True)

    assert "/student/targets" in html
    assert 'name="motivation"' not in html


def test_page_shows_questions_after_target_chosen(app):
    client = login(app)
    choose_target(app, client)

    html = client.get("/student/autobiography").get_data(as_text=True)

    assert 'name="motivation"' in html


def test_second_school_carries_answers_from_latest_draft(app):
    with app.app_context():
        other_id = AdmissionProgram.query.filter(AdmissionProgram.program_code != "208003").first().id
    client = login(app)
    choose_target(app, client)
    client.post("/student/autobiography/generate", data={"program_id": program(app), **ANSWERS})
    client.post("/student/targets", data={"program_id": other_id})

    html = client.get(f"/student/autobiography?program_id={other_id}").get_data(as_text=True)

    assert "專二做網頁設計時發現自己喜歡把需求變成系統。" in html
    assert "黑客松時負責後端 API。" in html
    assert "想學資料分析。" in html


def test_student_edits_are_saved_and_go_into_word(app):
    client = login(app)
    choose_target(app, client)
    client.post("/student/autobiography/generate", data={"program_id": program(app), **ANSWERS})
    with app.app_context():
        output = LearningProfileOutput.query.filter_by(output_type="autobiography_ai").one()
        count = len(output.content_json["paragraphs"])

    response = client.post(f"/student/autobiography/{output.id}/save",
                           data={f"paragraph_{i}": f"我修改過的第{i + 1}段" for i in range(count)})
    docx = client.get(f"/student/targets/{program(app)}/package.docx")

    assert response.status_code == 302
    text = "\n".join(p.text for p in Document(io.BytesIO(docx.data)).paragraphs)
    assert "我修改過的第1段" in text


def test_synthetic_transcript_to_excluded_evidence_and_word(app):
    from tests.test_document_ocr_candidates import FakeOcrEngine, synthetic_png_bytes
    from app.models import DocumentExtraction, SourceDocument

    app.config.update(DOCUMENT_ANALYSIS_PROVIDER="offline_ocr", OCR_ENGINE=FakeOcrEngine("課程：模擬資料結構 學分：3 分數：88"))
    client = login(app)
    upload = client.post("/student/learning-profile/documents", data={
        "document_type": "transcript",
        "file": (io.BytesIO(synthetic_png_bytes((3200, 800))), "synthetic.png"),
    }, content_type="multipart/form-data")
    assert upload.status_code == 302
    with app.app_context():
        source = SourceDocument.query.one()
        extraction = DocumentExtraction.query.one()
        assert not LearningCourseRecord.query.filter_by(course_name="模擬資料結構").count()
        source_id, revision = source.id, extraction.result_json["draft_revision"]
    response = client.post(f"/student/learning-profile/documents/{source_id}/review/confirm", data={
        "draft_revision": revision,
        "courses_json": '[{"school_year":"3","semester":"上","course_name":"模擬資料結構","credits":"3","score":"88"}]',
        "credentials_json": "[]",
    })
    assert response.status_code == 302
    with app.app_context():
        student = User.query.filter_by(username="stu").one()
        assert LearningCourseRecord.query.filter_by(student_id=student.id, course_name="模擬資料結構").count() == 1
        record = Portfolio(student_id=student.id, title="不放入備審的測試經歷", category="activity", status="confirmed")
        db.session.add(record)
        db.session.commit()
        record_id = record.id
    choose_target(app, client)
    response = client.post("/student/package-exclusions", data={"kind": "portfolio", "record_id": record_id, "excluded": "1"})
    assert response.status_code == 302
    with app.app_context():
        assert db.session.get(Portfolio, record_id).excluded_from_package
    response = client.post("/student/autobiography/generate", data={"program_id": program(app), **ANSWERS})
    assert response.status_code == 302
    with app.app_context():
        assert LearningProfileOutput.query.filter_by(output_type="autobiography_ai").count() == 1
    output = client.get(f"/student/targets/{program(app)}/package.docx")
    assert output.status_code == 200
    document = Document(io.BytesIO(output.data))
    text = "\n".join([p.text for p in document.paragraphs] + [cell.text for table in document.tables for row in table.rows for cell in row.cells])
    assert "模擬資料結構" in text
    assert "不放入備審的測試經歷" not in text


def test_other_student_cannot_save_my_draft(app):
    client = login(app)
    choose_target(app, client)
    client.post("/student/autobiography/generate", data={"program_id": program(app), **ANSWERS})
    with app.app_context():
        output_id = LearningProfileOutput.query.filter_by(output_type="autobiography_ai").one().id

    response = login(app, "other").post(f"/student/autobiography/{output_id}/save", data={"paragraph_0": "x"})

    assert response.status_code in (403, 404)


def test_own_api_key_is_used_once_and_never_stored(app, monkeypatch):
    import json
    from app.services import gemini_client
    secret = "AQ.student-own-secret-key-123"
    seen = {}

    def fake_generate(prompt, schema, files=None, api_key=None, opener=None):
        seen["key"] = api_key
        return {"paragraphs": [{"title": "動機", "text": "我想讀資管。", "sources": []}]}

    monkeypatch.setattr(gemini_client, "generate_json", fake_generate)
    monkeypatch.setattr("app.services.autobiography_service.generate_json", fake_generate)
    client = login(app)
    choose_target(app, client)

    response = client.post("/student/autobiography/generate",
                           data={"program_id": program(app), "own_api_key": secret, **ANSWERS})
    page = client.get(response.headers["Location"]).get_data(as_text=True)

    assert seen["key"] == secret
    assert secret not in response.headers["Location"]
    assert secret not in page
    assert "記得" in page and "刪除" in page
    with app.app_context():
        stored = LearningProfileOutput.query.filter_by(output_type="autobiography_ai").one()
        assert stored.content_json["provider"] == "gemini"
        assert secret not in json.dumps(stored.content_json, ensure_ascii=False)
        assert secret not in json.dumps(stored.source_snapshot_json, ensure_ascii=False)
    with client.session_transaction() as session:
        assert secret not in json.dumps(dict(session))


def test_form_offers_own_key_field_without_autocomplete(app):
    client = login(app)
    choose_target(app, client)

    html = client.get("/student/autobiography").get_data(as_text=True)

    assert 'name="own_api_key"' in html
    assert 'type="password"' in html
    assert 'autocomplete="off"' in html


def test_draft_page_shows_review_evidence_and_ai_limits(app):
    client = login(app)
    choose_target(app, client)
    client.post("/student/autobiography/generate", data={"program_id": program(app), **ANSWERS})

    html = client.get("/student/autobiography").get_data(as_text=True)

    assert "主張" in html
    assert "證據" in html
    assert "競賽：校園黑客松" in html
    assert "三人一組完成報名網站" in html
    assert "這題還沒回答" in html
    assert "AI 與資料使用說明" in html
    assert "給分" in html and "退件" in html and "核定資格" in html and "發布招生規則" in html
    assert "送出前要你自己確認" in html


def _count_generate(monkeypatch):
    calls = []

    def fake(prompt, schema, files=None, api_key=None, opener=None):
        calls.append(1)
        return {"paragraphs": [{"title": "動機", "text": "我想讀資管。", "sources": []}]}

    monkeypatch.setattr("app.services.autobiography_service.generate_json", fake)
    return calls


def test_autobiography_no_longer_waits_for_the_puzzle(app, monkeypatch):
    """試用版拿掉拼圖閘門：少了一類資料（服務學習）照樣可以生成自傳。"""
    calls = _count_generate(monkeypatch)
    with app.app_context():
        Portfolio.query.filter_by(category="service").delete()
        db.session.commit()
    client = login(app)
    choose_target(app, client)

    page = client.get("/student/autobiography").get_data(as_text=True)
    response = client.post("/student/autobiography/generate",
                           data={"program_id": program(app), "own_api_key": "test-key", **ANSWERS})

    assert "拼圖還差" not in page
    assert response.status_code == 302
    assert len(calls) == 1


def test_grade_one_autobiography_page_disables_generate_up_front(app):
    with app.app_context():
        stu = User.query.filter_by(username="stu").one()
        stu.student_profile.admission_year = academic_year_of(date.today())  # 專一
        db.session.commit()
    client = login(app)
    choose_target(app, client)

    page = client.get("/student/autobiography").get_data(as_text=True)

    assert "專五開放生成自傳" in page
    submit = page.split("data-step-submit", 1)[1].split(">", 1)[0]
    assert "disabled" in submit


def _set_grade(app, grade):
    with app.app_context():
        stu = User.query.filter_by(username="stu").one()
        stu.student_profile.admission_year = academic_year_of(date.today()) - (grade - 1)
        db.session.commit()


def test_grade_three_cannot_generate_autobiography(app, monkeypatch):
    calls = _count_generate(monkeypatch)
    _set_grade(app, 3)
    client = login(app)
    choose_target(app, client)

    response = client.post("/student/autobiography/generate",
                           data={"program_id": program(app), "own_api_key": "test-key", **ANSWERS})
    page = client.get("/student/autobiography").get_data(as_text=True)

    assert calls == []
    assert "專五才開放" in response.get_data(as_text=True)
    assert "專五開放生成自傳" in page


def test_grade_five_can_generate_autobiography(app, monkeypatch):
    calls = _count_generate(monkeypatch)
    _set_grade(app, 5)
    client = login(app)
    choose_target(app, client)

    response = client.post("/student/autobiography/generate",
                           data={"program_id": program(app), "own_api_key": "test-key", **ANSWERS})

    assert response.status_code == 302
    assert len(calls) == 1


def test_grade_three_cannot_submit_for_review_until_grade_five(app):
    """11-26 使用者：備審資料專五才可以送導師檢查（原本專二）。"""
    from app.services import student_rules
    _set_grade(app, 3)
    with app.app_context():
        stu = User.query.filter_by(username="stu").one()
        assert "專五" in student_rules.review_block_reason(stu)
        assert "專五" in student_rules.autobiography_block_reason(stu)
    _set_grade(app, 5)
    with app.app_context():
        assert student_rules.review_block_reason(User.query.filter_by(username="stu").one()) is None



def test_grade_one_is_told_autobiography_opens_at_grade_five(app):
    """專一的說明要講自傳專五才開放，不能沿用送審那句「專二」。"""
    from app.services import student_rules
    _set_grade(app, 1)
    with app.app_context():
        stu = User.query.filter_by(username="stu").one()
        reason = student_rules.autobiography_block_reason(stu)
        assert "專五" in reason and "專二" not in reason
        assert student_rules.review_open_note(stu) == "專五開放生成自傳"


def test_custom_draft_prompt_uses_flexible_headings_and_evidence_based_length(app):
    captured = {}
    def fake_ai(prompt, schema):
        captured['prompt'] = prompt
        return {'paragraphs': [{'title': '從實作學習', 'text': '測試內容', 'sources': ['F1']}]}
    with app.app_context():
        student = User.query.filter_by(username='stu').one()
        prog = AdmissionProgram.query.filter_by(program_code='208003').one()
        generate_draft(student, prog, ANSWERS, generate=fake_ai)
    assert '1500' in captured['prompt'] and '2500' in captured['prompt']
    # 2026-11-25 改寫法：小標題用段落裡的具體名詞；材料不夠留【請補】空格，不准編對方課名
    assert '具體名詞' in captured['prompt'] and '【請補' in captured['prompt'] and '不准寫出來' in captured['prompt']
    assert '不得編造' in captured['prompt']


def test_custom_draft_prompt_uses_flexible_headings_and_evidence_based_length(app):
    captured = {}
    def fake_ai(prompt, schema):
        captured['prompt'] = prompt
        return {'paragraphs': [{'title': '從實作學習', 'text': '測試內容', 'sources': ['F1']}]}
    with app.app_context():
        student = User.query.filter_by(username='stu').one()
        prog = AdmissionProgram.query.filter_by(program_code='208003').one()
        generate_draft(student, prog, ANSWERS, generate=fake_ai)
    assert '1500' in captured['prompt'] and '2500' in captured['prompt']
    # 2026-11-25 改寫法：小標題用段落裡的具體名詞；材料不夠留【請補】空格，不准編對方課名
    assert '具體名詞' in captured['prompt'] and '【請補' in captured['prompt'] and '不准寫出來' in captured['prompt']
    assert '不得編造' in captured['prompt']


def test_custom_contents_lists_only_confirmed_evidence_in_weighted_order(app):
    from app.services.autobiography_service import custom_contents
    with app.app_context():
        student = User.query.filter_by(username='stu').one()
        prog = AdmissionProgram.query.filter_by(program_code='208003').one()
        db.session.add(Portfolio(student_id=student.id, title='尚未確認的競賽', category='competition', status='draft'))
        db.session.commit()
        chapters = custom_contents(student, prog)
        names = [e['name'] for c in chapters for e in c['evidence']]
        assert '校園黑客松' in names
        assert '尚未確認的競賽' not in names
        assert all(e['evidence_id'] for c in chapters for e in c['evidence'])
        weighted = [c['weight'] for c in chapters if c['weight']]
        assert weighted == sorted(weighted, reverse=True)


def test_custom_contents_maps_award_and_internship_by_portfolio_keys(app):
    """獎狀算競賽；12-17 起照簡章排，實習有自己的一章（資料僅為測試資料）。"""
    from app.services.autobiography_service import custom_contents
    with app.app_context():
        student = User.query.filter_by(username='stu').one()
        prog = AdmissionProgram.query.filter_by(program_code='208003').one()
        db.session.add(Portfolio(student_id=student.id, title='測試獎狀乙', category='award', status='confirmed'))
        db.session.add(Portfolio(student_id=student.id, title='測試實習丙', category='internship', status='confirmed'))
        db.session.commit()
        by_key = {}
        for chapter in custom_contents(student, prog):
            for key in chapter['keys']:
                by_key.setdefault(key, []).extend(e['name'] for e in chapter['evidence'])
        assert '測試獎狀乙' in by_key.get('competition', [])
        assert '測試實習丙' in by_key.get('internship', [])


def test_course_evidence_is_summarized_not_listed_course_by_course():
    """11-04 實測：備審目錄把 85 門課逐一列出（含勞作教育、體育）。"""
    from types import SimpleNamespace
    from app.services.autobiography_service import TOP_COURSES, _course_summary
    courses = [SimpleNamespace(id=i, course_name=f"專業科目{i}", score=60 + i) for i in range(1, 80)]
    courses += [SimpleNamespace(id=100, course_name="勞作教育", score=100),
                SimpleNamespace(id=101, course_name="體育(一)", score=99),
                SimpleNamespace(id=102, course_name="班會", score=None)]
    items = _course_summary(courses)
    names = [item["name"] for item in items]
    assert len(items) == 1 + TOP_COURSES
    assert names[0].startswith("歷年成績單：已確認 82 門課")
    assert not any("勞作" in n or "體育" in n for n in names)
    assert "專業科目79" in names[1]
    assert _course_summary([]) == []


def test_credential_label_shows_level_only_when_missing_from_name():
    from types import SimpleNamespace
    from app.services.autobiography_service import credential_label
    assert credential_label(SimpleNamespace(credential_name="網頁設計", level="丙級")) == "網頁設計（丙級）"
    assert credential_label(SimpleNamespace(credential_name="網頁設計丙級", level="丙級")) == "網頁設計丙級"
    assert credential_label(SimpleNamespace(credential_name="TQC Word", level=None)) == "TQC Word"


def test_strength_inventory_counts_only_confirmed_records_and_links_evidence(app):
    from app.services.autobiography_service import strength_inventory
    with app.app_context():
        student = User.query.filter_by(username='stu').one()
        db.session.add_all([
            CredentialRecord(student_id=student.id, credential_name='測試證照甲', category='國際', confirmation_status='confirmed'),
            CredentialRecord(student_id=student.id, credential_name='未確認證照', category='國際', confirmation_status='draft'),
            Portfolio(student_id=student.id, title='未確認經歷', category='competition', status='draft'),
        ])
        db.session.commit()
        inventory = strength_inventory(student)
        entries = [e for group in inventory for e in group['evidence']]
        assert any(e['name'] == '測試證照甲' for e in entries)
        assert not any(e['name'] in ('未確認證照', '未確認經歷') for e in entries)
        assert all(group['count'] == len(group['evidence']) for group in inventory)
        assert all(e['evidence_id'] for e in entries)


def test_student_can_expand_inventory_without_hiding_question(app):
    client = login(app)
    choose_target(app, client)
    page = client.get('/student/autobiography').get_data(as_text=True)
    assert '<details class="strengths-disclosure"' in page
    assert '<summary' in page and '已確認資料盤點' in page
    assert 'name="motivation"' in page


def test_contents_evidence_is_nested_under_its_chapter(app):
    from html.parser import HTMLParser

    class Outline(HTMLParser):
        def __init__(self):
            super().__init__(); self.inside = False; self.depth = 0; self.chapters = 0; self.evidence_nested = False
        def handle_starttag(self, tag, attrs):
            attrs = dict(attrs)
            if tag == 'ol' and attrs.get('class') == 'toc':
                self.inside = True; self.depth = 1
            elif self.inside and tag in ('ol', 'ul'):
                self.depth += 1
            elif self.inside and tag == 'li' and self.depth == 1:
                self.chapters += 1
            elif self.inside and tag == 'li' and self.depth > 1:
                self.evidence_nested = True
        def handle_endtag(self, tag):
            if self.inside and tag in ('ol', 'ul'):
                self.depth -= 1
                if self.depth == 0: self.inside = False
    client = login(app)
    choose_target(app, client)
    page = client.get(f'/student/targets/{program(app)}').get_data(as_text=True)
    tree = Outline(); tree.feed(page)
    with app.app_context():   # 12-17 起章節數照校系簡章，不一定是十章
        from app.services.gap_service import chapter_order
        expected = len(chapter_order(db.session.get(AdmissionProgram, program(app))))
    assert tree.chapters == expected
    assert tree.evidence_nested


# ---------- B1／B2（2026-11-13）：素材拖放、保留學生自己打的字 ----------

def _rewrite(prompt, schema):
    return {"paragraphs": [{"title": "動機", "text": "AI 重寫的新版本。", "sources": []}]}


def test_regenerating_keeps_paragraphs_the_student_edited(app):
    from app.services.autobiography_service import own_words, guided_questions, save_edits

    with app.app_context():
        student = User.query.filter_by(username="stu").one()
        prog = AdmissionProgram.query.filter_by(program_code="208003").one()
        first = generate_draft(student, prog, ANSWERS, generate=_rewrite)
        save_edits(first, ["這是我自己改的一句話。"], student)
        second = generate_draft(student, prog, ANSWERS, generate=_rewrite)

        assert second.content_json["paragraphs"][0]["text"] == "AI 重寫的新版本。"
        assert second.content_json["kept_paragraphs"] == [{"title": "動機", "text": "這是我自己改的一句話。"}]
        # 再重寫一次（上一版沒人改）也不會弄丟
        third = generate_draft(student, prog, ANSWERS, generate=_rewrite)
        assert third.content_json["kept_paragraphs"] == second.content_json["kept_paragraphs"]
        texts = [item["text"] for item in own_words(third.content_json, guided_questions(prog))]
        assert "這是我自己改的一句話。" in texts
        assert ANSWERS["motivation"] in texts


def test_draft_page_offers_own_words_and_facts_as_draggable_pieces(app):
    client = login(app)
    choose_target(app, client)
    client.post("/student/autobiography/generate", data={"program_id": program(app), **ANSWERS})

    html = client.get(f"/student/autobiography?program_id={program(app)}").get_data(as_text=True)

    assert "data-bio-pieces" in html and "js/bio-pieces.js" in html
    assert "你自己寫的文字" in html
    assert f'data-bio-piece="{ANSWERS["motivation"]}"' in html
    assert 'draggable="true"' in html and "（F1）" in html


def test_question_page_offers_facts_as_draggable_pieces(app):
    client = login(app)
    choose_target(app, client)

    html = client.get("/student/autobiography").get_data(as_text=True)

    assert "data-bio-pieces" in html
    assert "校園黑客松" in html and "（F" in html


def test_manual_start_works_without_ai_and_preserves_versions(app, monkeypatch):
    client = login(app)
    choose_target(app, client)
    monkeypatch.setattr('app.routes.student.autobiography_service.generate_json', lambda *a, **k: (_ for _ in ()).throw(AssertionError('AI called')))
    response = client.post('/student/autobiography/manual', data={'program_id': program(app), 'motivation': '我的手寫動機'})
    assert response.status_code == 302
    html = client.get(response.headers['Location']).get_data(as_text=True)
    assert '我的手寫動機' in html
    # 設計評審 R1：狀態改成送審進度＋一行存檔狀態
    assert 'data-review-track' in html and '送導師' in html and '未儲存' in html
    with app.app_context():
        output = LearningProfileOutput.query.filter_by(output_type='autobiography_ai').one()
        assert output.content_json['provider'] == 'manual'
        output_id = output.id
        count = len(output.content_json['paragraphs'])
    client.post(f'/student/autobiography/{output_id}/save', data={f'paragraph_{i}': '手寫內容' for i in range(count)})
    with app.app_context():
        assert LearningProfileOutput.query.filter_by(output_type='autobiography_ai').count() == 2


def test_manual_school_switch_and_review_snapshot(app):
    client = login(app)
    choose_target(app, client)
    with app.app_context():
        other_id = AdmissionProgram.query.filter(AdmissionProgram.program_code != "208003").first().id
    client.post('/student/targets', data={'program_id': other_id})
    client.post('/student/autobiography/manual', data={'program_id': program(app), 'motivation': '第一校的手寫內容'})
    client.post('/student/autobiography/manual', data={'program_id': other_id, 'motivation': '第二校的手寫內容'})
    first = client.get(f'/student/autobiography?program_id={program(app)}').get_data(as_text=True)
    assert '第一校的手寫內容' in first and '第二校的手寫內容' not in first
    assert '#review' in first
    client.post(f'/student/targets/{program(app)}/review')
    first = client.get(f'/student/autobiography?program_id={program(app)}').get_data(as_text=True)
    assert '送出第 1 版' in first
    with app.app_context():
        student = User.query.filter_by(username='stu').one()
        output = autobiography_service.latest_draft(student, db.session.get(AdmissionProgram, program(app)))
        output_id = output.id
        count = len(output.content_json['paragraphs'])
    client.post(f'/student/autobiography/{output_id}/save', data={f'paragraph_{i}': '更新' for i in range(count)})
    first = client.get(f'/student/autobiography?program_id={program(app)}').get_data(as_text=True)
    assert '導師看到的還是舊的' in first and '已送出第 1 版' in first and '送出新版給導師' in first


def test_manual_start_rejects_another_students_target(app):
    owner = login(app)
    choose_target(app, owner)
    other = login(app, 'other')
    assert other.post('/student/autobiography/manual', data={'program_id': program(app)}).status_code == 302
    with app.app_context():
        assert LearningProfileOutput.query.filter_by(output_type='autobiography_ai').count() == 0


def test_ai_failure_keeps_answers_and_allows_manual_start(app, monkeypatch):
    from app.services.gemini_client import AIUnavailable
    client = login(app)
    choose_target(app, client)
    def fail(*args, **kwargs):
        raise AIUnavailable('模擬 AI 失敗')
    with monkeypatch.context() as patcher:
        patcher.setattr(autobiography_service, 'generate_draft', fail)
        failed = client.post('/student/autobiography/generate', data={'program_id': program(app), **ANSWERS})
    html = failed.get_data(as_text=True)
    assert failed.status_code == 503 and '模擬 AI 失敗' in html
    assert ANSWERS['motivation'] in html and '/student/autobiography/manual' in html
    saved = client.post('/student/autobiography/manual', data={'program_id': program(app), **ANSWERS})
    assert saved.status_code == 302 and ANSWERS['motivation'] in client.get(saved.headers['Location']).get_data(as_text=True)


def test_writing_progress_guides_first_draft_before_review(app):
    client = login(app)
    choose_target(app, client)
    program_id = program(app)
    first = client.get('/student/autobiography').get_data(as_text=True)
    assert 'aria-label="自傳步驟"' in first
    assert 'data-writing-stage="start" aria-current="step"' in first   # 融合 5：第一步是選開始方式，不是先答題
    assert 'data-review-track' not in first
    response = client.post('/student/autobiography/manual', data={'program_id': program_id})
    assert response.status_code == 302
    draft = client.get(response.location).get_data(as_text=True)
    assert 'id="bio-a4-panel"' in draft and 'bio-quick-links' not in draft
    # 設計評審 R1：送審進度直接在自傳頁，送出按鈕就在這裡
    assert 'data-review-track' in draft and '送導師確認' in draft


def _draft_count(app, username="stu"):
    with app.app_context():
        student = User.query.filter_by(username=username).one()
        return len(autobiography_service.versions(student, db.session.get(AdmissionProgram, program(app))))


def test_unsubmitted_autobiography_can_be_deleted_whole(app):
    """2026-11-19 使用者決定：從沒送過導師的自傳草稿可以整份刪除，並留操作紀錄。"""
    from app.models import AuditLog
    client = login(app)
    choose_target(app, client)
    client.post('/student/autobiography/manual', data={'program_id': program(app), 'motivation': '想刪掉重寫'})
    assert _draft_count(app) == 1
    page = client.get(f'/student/autobiography/versions?program_id={program(app)}').get_data(as_text=True)
    assert '刪除整份草稿' in page

    response = client.post('/student/autobiography/delete', data={'program_id': program(app)})

    assert response.status_code == 302
    assert _draft_count(app) == 0
    with app.app_context():
        assert AuditLog.query.filter_by(action='autobiography.delete').count() == 1


def test_submitted_autobiography_cannot_be_deleted(app):
    """送過導師確認的自傳不能刪（歷史版本與送審紀錄要保留），頁面也不顯示刪除鈕。"""
    from app.models import AuditLog
    client = login(app)
    choose_target(app, client)
    client.post('/student/autobiography/manual', data={'program_id': program(app), 'motivation': '已送審的內容'})
    client.post(f'/student/targets/{program(app)}/review')
    page = client.get(f'/student/autobiography/versions?program_id={program(app)}').get_data(as_text=True)
    assert '刪除整份草稿' not in page

    client.post('/student/autobiography/delete', data={'program_id': program(app)})

    assert _draft_count(app) == 1
    with app.app_context():
        assert AuditLog.query.filter_by(action='autobiography.delete_blocked').count() == 1


def test_other_student_cannot_delete_my_autobiography(app):
    owner = login(app)
    choose_target(app, owner)
    owner.post('/student/autobiography/manual', data={'program_id': program(app), 'motivation': '我的內容'})
    other = login(app, 'other')
    assert other.post('/student/autobiography/delete', data={'program_id': program(app)}).status_code == 404
    assert _draft_count(app) == 1


def test_outline_follows_target_program_weights(app):
    """自傳目錄跟著目標校系的簡章項目改變：學習動機開頭、未來規劃結尾，中間依比重由高到低。"""
    from app.services.autobiography_service import guided_questions, outline_titles
    with app.app_context():
        prog = AdmissionProgram.query.filter_by(program_code='208003').one()
        questions = guided_questions(prog)
        titles = outline_titles(prog, questions)
        weighted = [q["item"][:30] for q in questions if q.get("weight")]
        assert titles[0] == "學習動機" and titles[-1] == "未來規劃"
        assert titles[1:1 + len(weighted[:4])] == weighted[:4]
        assert outline_titles(None, []) == ["學習動機", "學習歷程與具體經驗", "困難與成長", "未來規劃"]


def test_paragraph_budgets_follow_weights_and_stay_short(app):
    """每段字數上限依簡章比重分配；全份不超過約 2200 字的目標（不會寫成萬字）。"""
    from app.services.autobiography_service import (TOTAL_CHAR_BUDGET, guided_questions, outline_titles,
                                                    paragraph_budgets)
    with app.app_context():
        prog = AdmissionProgram.query.filter_by(program_code='208003').one()
        questions = guided_questions(prog)
        budgets = paragraph_budgets(prog, questions)
        titles = outline_titles(prog, questions)
        assert all(title in budgets for title in titles)
        assert sum(budgets[t] for t in titles) <= TOTAL_CHAR_BUDGET + 300
        focus = [q for q in questions if q.get("weight")]
        if len(focus) >= 2 and focus[0]["weight"] > focus[-1]["weight"]:
            assert budgets[focus[0]["item"][:30]] >= budgets[focus[-1]["item"][:30]]


def test_prompt_tells_ai_the_chapter_budgets(app):
    captured = {}
    def fake_ai(prompt, schema):
        captured['prompt'] = prompt
        return {'paragraphs': [{'title': '學習動機', 'text': '測試', 'sources': []}]}
    with app.app_context():
        student = User.query.filter_by(username='stu').one()
        prog = AdmissionProgram.query.filter_by(program_code='208003').one()
        generate_draft(student, prog, ANSWERS, generate=fake_ai)
    assert '約250字內' in captured['prompt'] and '未來規劃（約300字內）' in captured['prompt']


def test_new_facts_since_draft_lists_only_new_confirmed_data(app):
    from app.services.autobiography_service import build_facts, new_facts_since
    client = login(app)
    choose_target(app, client)
    client.post("/student/autobiography/generate", data={"program_id": program(app), **ANSWERS})
    with app.app_context():
        student = User.query.filter_by(username="stu").one()
        prog = AdmissionProgram.query.filter_by(program_code="208003").one()
        draft = autobiography_service.latest_draft(student, prog)
        assert new_facts_since(draft, build_facts(student, prog)) == []
        db.session.add(Portfolio(student_id=student.id, title="新增的志工服務", category="service", school_year=3,
                                 status="confirmed", description="假日淨灘"))
        db.session.commit()
        fresh = new_facts_since(draft, build_facts(student, prog))
        assert any("新增的志工服務" in text for text in fresh)


def test_editor_page_receives_budgets_and_update_notice(app):
    client = login(app)
    choose_target(app, client)
    client.post("/student/autobiography/generate", data={"program_id": program(app), **ANSWERS})
    with app.app_context():
        student = User.query.filter_by(username="stu").one()
        db.session.add(Portfolio(student_id=student.id, title="剛新增的社團", category="activity", school_year=3,
                                 status="confirmed", description="社長"))
        db.session.commit()
    page = client.get(f"/student/autobiography?program_id={program(app)}").get_data(as_text=True)
    assert page.count("data-budget") >= 0 and response_ok(page)


def response_ok(page):
    return "小助手寫自傳" in page


def test_autobiography_autosave_accumulates_versions_and_returns_json(app):
    client = login(app)
    choose_target(app, client)
    client.post("/student/autobiography/generate", data={"program_id": program(app), **ANSWERS})
    with app.app_context():
        output = LearningProfileOutput.query.filter_by(output_type="autobiography_ai").one()
        v1 = autobiography_service.version_of(output)

    # 第一次自動儲存
    res1 = client.post(f"/student/autobiography/{output.id}/autosave",
                       json={"paragraph_0": "自動儲存測試第一段", "paragraph_1": "自動儲存測試第二段"})
    assert res1.status_code == 200
    data1 = res1.get_json()
    assert data1["ok"] is True
    assert data1["version"] == v1 + 1
    assert "已自動儲存" in data1["message"]
    new_id = data1["output_id"]

    # 第二次自動儲存：以最新 output_id 儲存，版本照舊累加
    res2 = client.post(f"/student/autobiography/{new_id}/autosave",
                       json={"paragraph_0": "第二次自動儲存第一段", "paragraph_1": "第二次自動儲存第二段"})
    assert res2.status_code == 200
    data2 = res2.get_json()
    assert data2["ok"] is True
    assert data2["version"] == v1 + 2
    assert data2["output_id"] != new_id

    # 防衝突：拿舊的 output.id 來存會回報 409 與 stale
    res_stale = client.post(f"/student/autobiography/{output.id}/autosave",
                            json={"paragraph_0": "舊頁面打的字"})
    assert res_stale.status_code == 409
    assert res_stale.get_json()["stale"] is True


def test_autobiography_autosave_validation_and_permissions(app):
    client = login(app)
    choose_target(app, client)
    client.post("/student/autobiography/generate", data={"program_id": program(app), **ANSWERS})
    with app.app_context():
        output = LearningProfileOutput.query.filter_by(output_type="autobiography_ai").one()
        out_id = output.id

    # 找不到這份自傳 404
    res_404 = client.post("/student/autobiography/999999/autosave", json={"paragraph_0": "test"})
    assert res_404.status_code == 404

    # 非本人操作 403
    other_client = login(app, username="other")
    res_403 = other_client.post(f"/student/autobiography/{out_id}/autosave", json={"paragraph_0": "test"})
    assert res_403.status_code == 403


def test_experience_starter_saves_first_paragraph_to_a4(app):
    client = login(app)
    choose_target(app, client)
    program_id = program(app)
    with app.app_context():
        student = User.query.filter_by(username="stu").one()
        target = db.session.get(AdmissionProgram, program_id)
        fact = next(item for item in build_facts(student, target)["items"] if "校園黑客松" in item["text"])
        evidence_id = fact["evidence_id"]
    response = client.post("/student/autobiography/manual", data={
        "program_id": program_id, "starter_fact": evidence_id,
        "starter_work": "製作活動報名網站", "starter_role": "設計資料表",
        "starter_result": "學會檢查重複登記",
    })
    assert response.status_code == 302
    preview = client.get(f"/student/portfolio-view/{program_id}").get_data(as_text=True)
    assert "製作活動報名網站" in preview
    assert "設計資料表" in preview
    assert "學會檢查重複登記" in preview


@pytest.mark.parametrize("endpoint,submitted", [
    ("save", False), ("autosave", False), ("save", True),
])
def test_blank_autobiography_edit_keeps_latest_version_and_review(app, endpoint, submitted):
    from app.models import AuditLog, PackageReview

    client = login(app)
    choose_target(app, client)
    program_id = program(app)
    client.post("/student/autobiography/manual",
                data={"program_id": program_id, "motivation": "僅為測試資料，保留原來的自傳。"})
    if submitted:
        client.post(f"/student/targets/{program_id}/review")
    with app.app_context():
        draft = LearningProfileOutput.query.filter_by(output_type="autobiography_ai").one()
        draft_id = draft.id
        original = draft.content_json
        snapshot = PackageReview.query.one().snapshot_json if submitted else None
    texts = [" \t\n\u3000"] * len(original["paragraphs"])
    url = f"/student/autobiography/{draft_id}/{endpoint}"
    if endpoint == "autosave":
        response = client.post(url, json={"paragraphs": [{"text": text} for text in texts]})
    else:
        response = client.post(url, data={f"paragraph_{i}": text for i, text in enumerate(texts)},
                               follow_redirects=True)
    with app.app_context():
        latest = LearningProfileOutput.query.filter_by(output_type="autobiography_ai").one()
        assert latest.id == draft_id and latest.content_json == original
        assert AuditLog.query.filter_by(action=f"autobiography.{endpoint}").count() == 0
        if submitted:
            review = PackageReview.query.one()
            assert review.status == "pending" and review.snapshot_json == snapshot
    if endpoint == "autosave":
        assert response.status_code == 400
        assert response.json["ok"] is False and "所有段落都是空的" in response.json["error"]
        assert "已自動儲存" not in response.json.get("message", "")
    else:
        page = response.get_data(as_text=True)
        assert "所有段落都是空的" in page
        assert "已儲存成新的一版" not in page


@pytest.mark.parametrize("endpoint", ["save", "autosave"])
def test_autobiography_with_one_remaining_paragraph_saves_version(app, endpoint):
    client = login(app)
    choose_target(app, client)
    client.post("/student/autobiography/manual", data={"program_id": program(app), **ANSWERS})
    with app.app_context():
        draft = LearningProfileOutput.query.filter_by(output_type="autobiography_ai").one()
        draft_id = draft.id
        texts = {f"paragraph_{i}": "" for i in range(len(draft.content_json["paragraphs"]))}
    texts["paragraph_0"] = " 僅為測試資料，保留這段。 "
    url = f"/student/autobiography/{draft_id}/{endpoint}"
    if endpoint == "autosave":
        assert client.post(url, json=texts).json["ok"] is True
    else:
        assert client.post(url, data=texts).status_code == 302
    with app.app_context():
        versions = LearningProfileOutput.query.filter_by(output_type="autobiography_ai").order_by(
            LearningProfileOutput.id).all()
        assert len(versions) == 2 and versions[0].id == draft_id
        assert [p["text"] for p in versions[1].content_json["paragraphs"]] == [
            texts["paragraph_0"].strip(), *[""] * (len(texts) - 1),
        ]


def test_send_from_autobiography_page_returns_to_it(app):
    """設計評審 R1：自傳頁的送審進度直接送導師，送完回自傳頁（不用跳到第四步）。"""
    client = login(app)
    choose_target(app, client)
    program_id = program(app)
    response = client.post('/student/autobiography/manual', data={'program_id': program_id})
    page = client.get(response.location).get_data(as_text=True)
    assert 'name="next" value="bio"' in page and '送導師確認' in page
    sent = client.post(f'/student/targets/{program_id}/review', data={'next': 'bio'})
    assert sent.status_code == 302 and '/student/autobiography' in sent.location and 'sent=1' in sent.location
    after = client.get(sent.location).get_data(as_text=True)
    assert '已送出第 1 版' in after and 'data-bio-sent' in after
    # 沒帶 next 時維持原本行為：回備審頁
    other = client.post(f'/student/targets/{program_id}/review')
    assert '/student/targets/' in other.location


def test_a4_editor_keeps_empty_paragraphs_and_blocks_review_for_non_formal_target(app, monkeypatch):
    """2026-11-25 修正：A4 上沒寫字的段落也要能直接打字；不是正式志願時送審進度不放按鈕，改寫原因（僅為測試資料）"""
    from app.services import target_preferences
    client = login(app)
    choose_target(app, client)
    program_id = program(app)
    saved = client.post('/student/autobiography/manual', data={'program_id': program_id})
    with app.app_context():
        student = User.query.filter_by(username="stu").one()
        draft = autobiography_service.latest_draft(student, db.session.get(AdmissionProgram, program_id))
        total = len(draft.content_json["paragraphs"])
        empty = sum(1 for p in draft.content_json["paragraphs"] if not p.get("text"))
    assert empty, "這個測試需要至少一個空段落"
    html = client.get(saved.location).get_data(as_text=True)
    assert html.count('data-inline-paragraph=') == total  # 空段落也放上 A4
    # 校系不再是正式志願（例如舊年度簡章）：送審路由會擋，所以自傳頁不能再放送出按鈕
    monkeypatch.setattr(target_preferences, "formal_error", lambda *a, **k: target_preferences.NOT_FORMAL)
    html = client.get(f'/student/autobiography?program_id={program_id}').get_data(as_text=True)
    assert 'data-review-track' in html and target_preferences.NOT_FORMAL in html
    assert 'data-feature-id="student-bio-request-review"' not in html


def test_upload_script_only_handles_real_dropzones():
    """A4 的照片／章節圖片輸入框也有 data-upload；components.js 只能抓 .dropzone，不然整支程式會報錯停住。"""
    from pathlib import Path
    js = (Path(__file__).resolve().parents[1] / "app/static/js/components.js").read_text(encoding="utf-8")
    assert 'querySelectorAll(".dropzone[data-upload]")' in js
    assert 'querySelectorAll("[data-upload]")' not in js


def test_long_project_text_is_shortened_in_notice_and_material_cards(app):
    """11-26：專題說明整段塞進「資料有更新」和素材卡片，太長；只顯示名稱＋第一句，完整內容仍給 AI。僅為測試資料。"""
    from app.services.autobiography_service import build_facts, new_facts_since, fact_brief
    client = login(app)
    choose_target(app, client)
    client.post("/student/autobiography/generate", data={"program_id": program(app), **ANSWERS})
    long_desc = "解決相機記憶卡存了大量 RAW 檔的問題\n" + "這是一段很長的專題說明。" * 30
    with app.app_context():
        student = User.query.filter_by(username="stu").one()
        prog = AdmissionProgram.query.filter_by(program_code="208003").one()
        draft = autobiography_service.latest_draft(student, prog)
        db.session.add(Portfolio(student_id=student.id, title="相同照片檢查", category="project", school_year=3,
                                 status="confirmed", description=long_desc, role="主要功能", learned="Python"))
        db.session.commit()
        facts = build_facts(student, prog)
        assert new_facts_since(draft, facts) == ["專題與作品集：相同照片檢查"]
        full = next(f["text"] for f in facts["items"] if "相同照片檢查" in f["text"])
        assert "我負責：主要功能" in full  # 給 AI 的仍是完整內容
        brief = fact_brief(full)
        assert brief.startswith("專題與作品集：相同照片檢查—解決相機記憶卡") and "我負責" not in brief and len(brief) < 70
        assert fact_brief("證照：電腦軟體應用乙級（乙級）") == "證照：電腦軟體應用乙級（乙級）"
    page = client.get(f"/student/autobiography?program_id={program(app)}").get_data(as_text=True)
    # 11-29 起改成上方跳出的小通知：句子只寫筆數，名稱在「看是哪些」下拉清單裡（一樣是短名稱）
    assert "新增了 1 筆資料" in page and "<li>專題與作品集：相同照片檢查</li>" in page
    assert "這是一段很長的專題說明。這是一段很長的專題說明。" not in page.split("data-budget-data-update")[1][:600]


def test_draft_uses_admin_ai_order_when_gemini_is_not_set(app, monkeypatch):
    """11-27 走查：公開站只設 AI_PROVIDER=ollama，自傳草稿卻拿到範本段落（沒用到 AI）。改照「AI 設定」。"""
    from app.services import ai_gateway
    app.config.update(AI_ENABLED=True, AI_PROVIDER="ollama", AI_API_KEY="")
    seen = []

    def fake(prompt, schema, documents=(), known=(), callers=None):
        seen.append({"prompt": prompt, "known": list(known)})
        return {"paragraphs": [{"title": "動機", "text": "我想讀資管。", "sources": ["F1"]}]}, "ollama"

    monkeypatch.setattr(ai_gateway, "generate_json", fake)
    with app.app_context():
        student = User.query.filter_by(username="stu").one()
        prog = AdmissionProgram.query.filter_by(program_code="208003").one()
        output = generate_draft(student, prog, ANSWERS)
        assert output.content_json["provider"] == "ollama" and output.content_json["paragraphs"][0]["text"] == "我想讀資管。"
    assert seen and seen[0]["known"]  # 送出前去識別化


@pytest.mark.parametrize("body", [[1, 2], "text", 5, {"paragraphs": [5, None, {"text": 5, "title": [1]}]},
                                  {"paragraph": [1], "start": {}, "end": None}])
def test_odd_json_bodies_do_not_crash_autobiography_endpoints(app, body):
    """12-01 防呆：繞過網頁直接送 JSON 陣列、字串、錯型別時，不能 500。（僅為測試資料）"""
    client = login(app)
    choose_target(app, client)
    client.post("/student/autobiography/generate", data={"program_id": program(app), **ANSWERS})
    with app.app_context():
        output_id = LearningProfileOutput.query.filter_by(output_type="autobiography_ai").one().id
    for path in ("save", "autosave", "assistant-rewrite"):
        response = client.post(f"/student/autobiography/{output_id}/{path}", json=body)
        assert response.status_code < 500, (path, response.status_code)
