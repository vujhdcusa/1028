"""AI 一鍵寫初稿（使用者 2026-12-02）：不用先回答題目，AI 只用已確認的資料寫；原本「先自己寫」的路不變。（僅為測試資料）"""
from app.models import AdmissionProgram, LearningProfileOutput, User
from app.services.autobiography_service import generate_draft
from tests.test_autobiography import app, choose_target, login, program  # noqa: F401


def test_one_click_generates_without_any_answer(app):
    client = login(app)
    choose_target(app, client)

    response = client.post("/student/autobiography/generate", data={"program_id": program(app), "auto": "1"})

    assert response.status_code == 302 and "started=auto" in response.headers["Location"]
    html = client.get(response.headers["Location"]).get_data(as_text=True)
    assert 'data-bio-started="auto"' in html and "已確認的資料" in html
    assert "校園黑客松" in html  # 沒接 AI 時用已確認資料直接排好
    with app.app_context():
        content = LearningProfileOutput.query.order_by(LearningProfileOutput.id.desc()).first().content_json
        assert content["start_mode"] == "auto" and content["edited"] is False
        assert any("【請補" in p["text"] for p in content["paragraphs"])  # 沒資料的地方留空格，不編


def test_old_path_still_requires_own_words(app):
    client = login(app)
    choose_target(app, client)

    response = client.post("/student/autobiography/generate", data={"program_id": program(app)})

    assert response.status_code == 400
    assert "自己的話" in response.get_data(as_text=True)


def test_one_click_prompt_uses_confirmed_data_and_forbids_fabrication(app):
    seen = {}

    def fake_ai(prompt, schema):
        seen["prompt"] = prompt
        return {"paragraphs": [{"title": "學習歷程與具體經驗", "text": "我參加過校園黑客松。【請補：你負責哪一部分？】",
                                "sources": ["F1", "F99"]}]}

    with app.app_context():
        student = User.query.filter_by(username="stu").one()
        prog = AdmissionProgram.query.filter_by(program_code="208003").one()
        output = generate_draft(student, prog, {}, generate=fake_ai, auto=True)

        assert "校園黑客松" in seen["prompt"] and "不得編造" in seen["prompt"] and "【請補" in seen["prompt"]
        assert "學生還沒寫過任何回答" in seen["prompt"]
        assert output.content_json["start_mode"] == "auto"
        assert output.content_json["paragraphs"][0]["sources"] == ["F1"]  # 不存在的資料編號被濾掉


def test_start_page_offers_one_click_button(app):
    client = login(app)
    choose_target(app, client)

    html = client.get(f"/student/autobiography?program_id={program(app)}").get_data(as_text=True)

    assert 'data-bio-start="auto"' in html and 'name="auto" value="1"' in html


def test_teacher_sees_one_click_flag_until_student_edits(app):
    from app.extensions import db
    from app.models import ClassAdvisor

    client = login(app)
    choose_target(app, client)
    client.post("/student/autobiography/generate", data={"program_id": program(app), "auto": "1"})
    with app.test_request_context():
        student = User.query.filter_by(username="stu").one()
        teacher = User(username="tea", display_name="tea", role="teacher")
        teacher.set_password("pw")
        db.session.add(teacher)
        db.session.flush()
        db.session.add(ClassAdvisor(teacher_id=teacher.id, class_name=student.student_profile.class_name, school_year=115))
        db.session.commit()
        student_id = student.id
        output_id = LearningProfileOutput.query.order_by(LearningProfileOutput.id.desc()).first().id

    page = login(app, "tea").get(f"/teacher/students/{student_id}/autobiography/{output_id}/edit")

    assert page.status_code == 200
    assert "data-bio-auto-flag" in page.get_data(as_text=True)


def test_student_with_draft_sees_one_click_button_and_old_version_is_kept(app):
    """12-02：已有草稿的學生不用按「重新回答」，草稿頁就有一鍵按鈕；按下另存新版，舊版還在。"""
    client = login(app)
    choose_target(app, client)
    pid = program(app)
    client.post("/student/autobiography/start", data={"program_id": pid, "mode": "blank"})

    html = client.get(f"/student/autobiography?program_id={pid}").get_data(as_text=True)
    assert "data-bio-auto-again" in html and "data-bio-start-band" not in html  # 草稿頁，不是開始畫面

    assert client.post("/student/autobiography/generate", data={"program_id": pid, "auto": "1"}).status_code == 302
    with app.app_context():
        drafts = LearningProfileOutput.query.order_by(LearningProfileOutput.id).all()
        assert len(drafts) == 2 and drafts[0].content_json["start_mode"] == "blank"
        assert drafts[1].content_json["start_mode"] == "auto" and drafts[1].content_json["version"] == 2


def _turn_off_own_key(app):
    from app.extensions import db
    from app.models import SystemSetting
    with app.app_context():
        SystemSetting.query.filter_by(key="show_own_gemini_key").delete()
        db.session.commit()


def test_own_key_field_is_hidden_until_admin_turns_it_on(app):
    """12-02：「用自己的 Gemini 金鑰」收在管理員的功能開關裡，預設學生看不到。"""
    client = login(app)
    choose_target(app, client)
    url = f"/student/autobiography?program_id={program(app)}"
    assert 'name="own_api_key"' in client.get(url).get_data(as_text=True)  # 測試環境預先開著
    _turn_off_own_key(app)
    html = client.get(url).get_data(as_text=True)
    assert 'name="own_api_key"' not in html and "用自己的金鑰不限次數" not in html


def test_posted_own_key_is_ignored_when_switch_is_off(app, monkeypatch):
    from app.services import autobiography_service
    from tests.test_autobiography import ANSWERS
    seen = {}
    original = autobiography_service.generate_draft

    def spy(student, prog, answers, generate=None, api_key=None, auto=False):
        seen["api_key"] = api_key
        return original(student, prog, answers, generate=generate, api_key=None, auto=auto)

    monkeypatch.setattr(autobiography_service, "generate_draft", spy)
    client = login(app)
    choose_target(app, client)
    _turn_off_own_key(app)
    response = client.post("/student/autobiography/generate",
                           data={"program_id": program(app), "own_api_key": "should-not-be-used", **ANSWERS})
    assert response.status_code == 302 and "used_own_key" not in response.headers["Location"]
    assert not seen["api_key"]


def test_own_key_switch_is_off_by_default(app):
    from app.services import feature_switches
    assert "own_gemini_key" in feature_switches.SWITCHES
    _turn_off_own_key(app)
    with app.app_context():
        assert feature_switches.is_enabled("own_gemini_key") is False


def test_teacher_comment_is_saved_when_hidden_duplicate_box_is_empty(app):
    """12-03 使用者：「沒辦法送出註解」。同一段的註解框有兩份、掛同一個表單，送來兩個 text（藏起來的那份是空的）。"""
    from app.extensions import db
    from app.models import AutobiographyComment, ClassAdvisor

    client = login(app)
    choose_target(app, client)
    client.post("/student/autobiography/generate", data={"program_id": program(app), "auto": "1"})
    with app.test_request_context():
        student = User.query.filter_by(username="stu").one()
        teacher = User(username="tea2", display_name="tea2", role="teacher")
        teacher.set_password("pw")
        db.session.add(teacher)
        db.session.flush()
        db.session.add(ClassAdvisor(teacher_id=teacher.id, class_name=student.student_profile.class_name, school_year=115))
        db.session.commit()
        student_id = student.id
        output_id = LearningProfileOutput.query.order_by(LearningProfileOutput.id.desc()).first().id

    response = login(app, "tea2").post(f"/teacher/students/{student_id}/autobiography/{output_id}/comments",
                                       data={"paragraph": "0", "text": ["", "這一段請補充你負責的部分"]})
    assert response.status_code == 302
    with app.app_context():
        assert AutobiographyComment.query.one().text == "這一段請補充你負責的部分"


def test_comment_script_no_longer_relies_on_required_hidden_box():
    from pathlib import Path
    script = (Path(__file__).resolve().parent.parent / "app" / "static" / "js" / "autobiography-comments.js").read_text(encoding="utf-8")
    assert "field.required = false" in script and "field.disabled = true" in script
