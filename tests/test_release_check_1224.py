"""2026-12-24 換新版前第二次檢查找到的 15 項。全部假資料，僅為測試資料。"""
from types import SimpleNamespace
from urllib.error import HTTPError

import pytest

from app.extensions import db
from app.models import (AdmissionProgram, CredentialRecord, DocumentExtraction, LearningCourseRecord, SourceDocument, User)
from app.services import admission_agent_service, admission_channel_agents as channels, agent_file_tool, assistant_agent_service as agent
from app.services import assistant_service, certificate_name_check as names, journey_service, package_zip, upkeep_files, upkeep_values
from app.services.autobiography_review import unsupported_sentences
from tests.test_transcript_identity_1224 import app, header  # noqa: F401

COURSE = {"course_name": "管理學", "credits": 3, "score": 95, "semester": "上", "grade_level": "1年級"}


# ---------- 簡章 Agent（本機 AI） ----------

def reader(monkeypatch, school, channel, pages, want):
    """假 AI：只會照第一個看到的 want 字樣回答，並記下收到哪些頁。"""
    monkeypatch.setattr(channels, "_local_only", lambda: True)
    prompts = []

    def generate(prompt, schema):
        prompts.append(prompt)
        page = next((n for n, text in enumerate(pages, 1) if f"【PDF 第 {n} 頁】" in prompt and want in text), None)
        if page is None:
            return {"departments": []}
        weights = [int(w) for w in __import__("re").findall(r"(\d+)%", pages[page - 1])]
        return {"departments": [{"name": "資訊管理系", "page": page, "items_page": page, "items": [
            {"name": label, "weight": weight} for label, weight in zip(("歷年成績", "專題"), weights)]}]}
    programs = [{"name": "資訊管理系", "class_name": "", "pid": "", "quota": None}]
    rows = channels.read_brochure(school, channel, 115, {"url": "https://x.edu.tw/a.pdf", "pages": pages}, programs, generate)
    return [item["weight"] for item in rows[0]["items"]], prompts


def test_local_ai_never_reads_another_schools_page(monkeypatch):
    pages = ["甲科技大學 資訊管理系 歷年成績 30% 專題 70%", "乙科技大學 資訊管理系 歷年成績 60% 專題 40%"]
    weights, prompts = reader(monkeypatch, "乙科技大學", "skill", pages, "%")
    assert weights == [60, 40] and all("甲科技大學" not in prompt for prompt in prompts)


@pytest.mark.parametrize("filler", [0, 5000])
def test_local_ai_also_reads_the_shared_score_page(monkeypatch, filler):
    pages = ["資訊管理系 名額 30 名", "各系共用評分 歷年成績 60% 專題 40%", "附錄" * filler]
    weights, prompts = reader(monkeypatch, "測試科技大學", "night", pages, "%")
    assert weights == [60, 40] and all("附錄附錄" not in prompt for prompt in prompts)


def test_transfer_quota_survives_the_saved_list(app, monkeypatch):  # noqa: F811
    monkeypatch.setattr(channels.forms, "channel_of", lambda row: "tech_transfer")
    with app.app_context():
        db.session.add(AdmissionProgram(program_code="T", admission_year=115, school_name="測試科技大學", department_name="資訊管理系",
                                        admission_category="轉學考", status="candidate", data_origin="agent",
                                        source_note="115 學年度科技大學轉學考；二年級 5 名；三年級 3 名；簡章第 3 頁"))
        db.session.commit()
        row = channels.saved_schools("tech_transfer", 115)[0]["stored"][0]
        assert "二年級 5 名；三年級 3 名" in channels._note("tech_transfer", 115, {**row, "page": 3}, {"url": "https://x.edu.tw/a.pdf"})


def test_missing_page_is_not_described_as_try_again():
    error = lambda code: admission_agent_service.readable_error(HTTPError("https://x.edu.tw", code, "x", None, None))  # noqa: E731
    assert "找不到網頁" in error(404) and "稍後再試" not in error(404)
    assert "不讓系統讀取" in error(403) and "稍後再試" in error(503)


# ---------- 姓名學號比對與待導師確認 ----------

@pytest.mark.parametrize("name, number, expected", [
    ("王小明", "11100001", "similar"), ("王小明", "1110000011", "match"), ("王小明", "1111000001", "similar"),
    ("劉大美", "11100001", "mismatch"), ("王小明", "111999999", "mismatch"),
])
def test_one_missing_or_extra_digit_is_not_someone_else(app, name, number, expected):  # noqa: F811
    with app.app_context():
        assert names.compare_transcript(header(name, number), User.query.filter_by(role="student").one()) == expected


def test_account_without_numeric_student_number_uses_the_name_only():
    student = SimpleNamespace(display_name="王小明", username="demo", student_profile=SimpleNamespace(student_no="DEMO-0001"))
    assert names.compare_transcript(header("王小明", "111000001"), student) == "match"
    assert names.compare_transcript(header("劉大美", "111000001"), student) == "mismatch"


def waiting_document(courses):
    student = User.query.filter_by(role="student").one()
    document = SourceDocument(owner_id=student.id, document_type="transcript", display_name="成績單.png", file_path="missing.png",
                              sha256="2" * 64, status="confirmed")
    db.session.add(document)
    db.session.flush()
    db.session.add(DocumentExtraction(source_document_id=document.id, provider="rapidocr", status="confirmed", result_json={
        "document_type": "transcript", "courses": courses, "credentials": [], "draft_revision": "r1", "name_check": "mismatch"}))
    for course in courses:
        db.session.add(LearningCourseRecord(student_id=student.id, source_document_id=document.id, normalized_course_name=course["course_name"],
                                            school_year=1, confirmation_status="awaiting_teacher", **course))
    db.session.commit()
    return student, document


def test_waiting_document_is_not_given_out_or_counted(app):  # noqa: F811
    with app.app_context():
        student, document = waiting_document([COURSE])
        tools = {tool.name: tool for tool in agent_file_tool.document_tools(student)}
        call = lambda name, **kw: getattr(tools[name], "run", None) or tools[name].func  # noqa: E731
        payload = call("get_my_document")(document_id=str(document.id))
        assert "courses" not in payload and "待導師確認" in payload["summary"]
        assert call("list_my_documents")()["documents"][0]["status"] == "awaiting_teacher"
        journey = journey_service.build_journey(student)
        assert journey["totals"]["grades"] == 0 and "grades" in journey["missing_categories"]
        skipped = []
        assert package_zip._kept_documents(student, [], skipped) == [] and "導師確認後才會放" in skipped[0]
    client = app.test_client()
    client.post("/login", data={"username": "111000001", "password": "pw"})
    page = client.get("/student/files").get_data(as_text=True)
    assert "導師確認後才會放進備審" in page and "會放進備審打包" not in page


def test_same_course_twice_in_one_transcript_becomes_one(app):  # noqa: F811
    with app.app_context():
        _student, document = waiting_document([COURSE, COURSE])
        names.verify_by_teacher(document, User.query.filter_by(role="teacher").one())
        db.session.commit()
        assert [row.confirmation_status for row in LearningCourseRecord.query.all()] == ["confirmed"]


def test_teacher_confirmation_survives_reanalysis(app, monkeypatch, tmp_path):  # noqa: F811
    with app.app_context():
        _student, document = waiting_document([COURSE])
        source = tmp_path / "成績單.png"
        source.write_bytes(b"synthetic")
        document.file_path = str(source)
        names.verify_by_teacher(document, User.query.filter_by(role="teacher").one())
        db.session.commit()
        document_id = document.id
    fresh = {"document_type": "transcript", "courses": [COURSE], "credentials": [], "identity_words": [header("劉大美", "111999999")]}
    monkeypatch.setattr("app.routes.student.analyze_document", lambda *_: fresh)
    client = app.test_client()
    client.post("/login", data={"username": "111000001", "password": "pw"})
    assert client.post(f"/student/learning-profile/documents/{document_id}/reanalyze").status_code == 302
    with app.app_context():
        document = db.session.get(SourceDocument, document_id)
        assert document.extraction.result_json["name_check"] == "mismatch"
        assert names.confirmation_status(document, document.owner) == "confirmed"


# ---------- 小助手與自傳 ----------

@pytest.mark.parametrize("question", [
    "我還差幾學分才能考二技或插大？", "我學分還差多少才可以報二技或插大", "二技和插大報名時間差多久？", "報名北商資管系有限制科系嗎？",
    "北商進修部有幾個系可以選？", "北商日間部有幾個系要統測才能報？", "我選北商，加權多少？系上看什麼", "我證照沒考到，學分還差幾學分才能畢業",
])
def test_fixed_answers_leave_other_questions_alone(app, monkeypatch, question):  # noqa: F811
    program = SimpleNamespace(school_name="國立臺北商業大學", admission_year=115)
    monkeypatch.setattr(assistant_service, "mentioned_programs", lambda *_: ([program], []))
    with app.app_context():
        assert agent.rule_answer(User.query.filter_by(role="student").one(), question) is None


@pytest.mark.parametrize("question", ["北商最多可以報幾個系？", "北商可以填幾個志願", "北商最多能選多少科系？", "報北商的系有上限嗎？"])
def test_how_many_departments_is_still_answered(app, monkeypatch, question):  # noqa: F811
    program = SimpleNamespace(school_name="國立臺北商業大學", admission_year=115)
    monkeypatch.setattr(assistant_service, "mentioned_programs", lambda *_: ([program], []))
    with app.app_context():
        assert "國立臺北商業大學" in agent.rule_answer(User.query.filter_by(role="student").one(), question)[0]


def test_certificate_remedy_follows_the_edited_rules(app, monkeypatch):  # noqa: F811
    original = upkeep_files.text
    monkeypatch.setattr(upkeep_files, "text", lambda kind, name: original(kind, name).replace("加選六學分", "加選九學分"))
    monkeypatch.setattr(upkeep_values, "certificate_rule", lambda year: {"from": 111, "minimum": 4, "input_limit": 9, "basis": ""})
    with app.app_context():
        answer = agent.rule_answer(User.query.filter_by(role="student").one(), "證照沒考到怎麼辦？會影響畢業嗎")[0]
    assert "4 張證照" in answer and "加選九學分" in answer and "三張" not in answer.split("沒考到")[0]


@pytest.mark.parametrize("sentence", ["我和同學會一起討論系統架構。", "考完國中學會考後我進入五專。", "在大學會計課之外我也喜歡寫程式。"])
def test_words_that_only_look_like_learned_are_not_flagged(sentence):
    assert unsupported_sentences(sentence, [{"text": "課程：會計學"}], {}) == []
