"""資管科小助手（AI Agent）：會呼叫工具查資料、守權限、不保存對話內容。"""
import json

import pytest

from app import create_app
from app.extensions import db
from app.models import AgentTask, ClassAdvisor, CredentialRecord, StudentProfile, User
from app.services import assistant_service
from app.services.admission_service import import_seed_programs
from app.services.knowledge_service import search
from app.services.teacher_scope import effective_school_year


@pytest.fixture()
def app(tmp_path):
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True, "UPLOAD_FOLDER": str(tmp_path)})
    with app.app_context():
        db.create_all()
        import_seed_programs()
        for username, role in (("stu", "student"), ("other", "student"), ("teacher", "teacher"), ("admin", "admin")):
            user = User(username=username, display_name=username, role=role)
            user.set_password("pw")
            db.session.add(user)
        db.session.flush()
        stu = User.query.filter_by(username="stu").one()
        other = User.query.filter_by(username="other").one()
        db.session.add(StudentProfile(user_id=stu.id, student_no="111534100", class_name="資管科三甲", admission_year=113))
        db.session.add(StudentProfile(user_id=other.id, student_no="111534200", class_name="資管科三乙", admission_year=113))
        db.session.add(CredentialRecord(student_id=stu.id, credential_name="網頁設計丙級", level="丙級"))
        teacher = User.query.filter_by(username="teacher").one()
        db.session.add(ClassAdvisor(teacher_id=teacher.id, class_name="資管科三甲", school_year=effective_school_year()))
        db.session.commit()
    yield app


def user(app, username):
    return User.query.filter_by(username=username).one()


def scripted(*turns):
    """假的 Gemini：依序回傳設定好的回合（工具呼叫或文字），並記錄收到的內容。"""
    seen = []

    def chat(contents, tools, instruction):
        seen.append({"contents": json.loads(json.dumps(contents, ensure_ascii=False)), "tools": tools,
                     "instruction": instruction})
        return turns[len(seen) - 1]

    chat.seen = seen
    return chat


def call(name, **args):
    return {"role": "model", "parts": [{"functionCall": {"name": name, "args": args}}]}


def text(value):
    return {"role": "model", "parts": [{"text": value}]}


def test_knowledge_search_finds_graduation_rule():
    results = search("畢業門檻要幾張證照")

    assert results and "畢業門檻" in results[0]["title"]
    assert "三張" in results[0]["text"] or any("三張" in r["text"] for r in results)


def test_student_agent_calls_tools_then_answers(app):
    chat = scripted(call("search_department_rules", query="畢業門檻 證照"), call("get_my_overview"),
                    text("你已有網頁設計丙級，建議下一張先準備資料庫應用乙級。"))
    with app.app_context():
        # 12-01：問「畢業還差什麼」「證照還差幾張」現在由系統直接算（見 test_assistant_graduation_answer.py），不經過 AI；
        # 這個測試要測的是「AI 呼叫工具再回答」的流程，所以改用要 AI 給建議、不會被攔下的問法
        result = assistant_service.ask(user(app, "stu"), "我下一張證照先準備哪一張比較好？", chat=chat)

    assert "建議下一張先準備" in result["answer"]
    assert result["steps"] == ["查科上規定", "查你的資料"]
    assert any("畢業門檻" in s["title"] for s in result["sources"])
    tool_reply = chat.seen[2]["contents"][-1]["parts"][0]["functionResponse"]
    assert tool_reply["name"] == "get_my_overview"
    assert "網頁設計丙級" in json.dumps(tool_reply, ensure_ascii=False)


def test_student_tools_do_not_include_teacher_tools(app):
    chat = scripted(text("好"))
    with app.app_context():
        assistant_service.ask(user(app, "stu"), "嗨", chat=chat)

    names = {tool["name"] for tool in chat.seen[0]["tools"]}
    assert "list_my_class_students" not in names and "get_student_overview" not in names
    assert "get_my_overview" in names


def test_teacher_cannot_query_student_from_other_class(app):
    chat = scripted(call("get_student_overview", student_ref="學生代號999"), text("無法查詢"))
    with app.app_context():
        assistant_service.ask(user(app, "teacher"), "查 111534200", chat=chat)

    reply = chat.seen[1]["contents"][-1]["parts"][0]["functionResponse"]["response"]["result"]
    assert "不是你負責班級" in reply["error"]
    assert "other" not in json.dumps(reply, ensure_ascii=False)


def test_teacher_lists_only_own_class(app):
    chat = scripted(call("list_my_class_students"), text("本班 1 人"))
    with app.app_context():
        assistant_service.ask(user(app, "teacher"), "本班有誰？", chat=chat)

    students = chat.seen[1]["contents"][-1]["parts"][0]["functionResponse"]["response"]["result"]["students"]
    assert [s["student_ref"] for s in students] == ["學生代號1"]
    assert all("student_no" not in s and "name" not in s for s in students)


def test_conversation_text_is_not_stored(app):
    chat = scripted(call("get_my_overview"), text("這是回答"))
    with app.app_context():
        assistant_service.ask(user(app, "stu"), "我的祕密問題", chat=chat)
        task = AgentTask.query.filter_by(task_type="assistant_chat").one()

        stored = json.dumps(task.result_json, ensure_ascii=False)
        assert task.status == "succeeded"
        assert "我的祕密問題" not in stored and "這是回答" not in stored
        assert "查你的資料" in stored


def test_loop_stops_after_max_steps(app):
    chat = scripted(*[call("get_my_overview")] * assistant_service.MAX_STEPS)
    with app.app_context():
        result = assistant_service.ask(user(app, "stu"), "一直查", chat=chat)

    assert "換個問法" in result["answer"]
    assert len(chat.seen) == assistant_service.MAX_STEPS


def test_without_api_key_route_gives_friendly_message(app):
    client = app.test_client()
    client.post("/login", data={"username": "stu", "password": "pw"})

    response = client.post("/assistant/ask", data={"message": "畢業門檻？", "history": "[]"})

    assert response.status_code == 200
    assert "沒有開啟" in response.get_json()["answer"]


def test_without_api_key_still_quotes_department_rules_with_sources(app):
    """11-12 驗收：展示站沒有 AI 金鑰時，小助手只會說「沒有開啟」；改成仍從科上文件節錄段落並附來源。"""
    client = app.test_client()
    client.post("/login", data={"username": "stu", "password": "pw"})

    result = client.post("/assistant/ask", data={"message": "畢業門檻要幾張證照？", "history": "[]"}).get_json()

    assert "沒有開啟" in result["answer"]
    assert "原文節錄" in result["answer"] and "畢業門檻" in result["answer"]
    assert any("畢業門檻" in s["title"] for s in result["sources"])
    assert result["steps"] == ["查科上規定"]
    assert {"label": "查看畢業門檻提醒", "url": "/student/graduation-check"} in result["links"]


def test_offline_answer_says_so_when_nothing_matches():
    answer, sources = assistant_service.offline_answer("ㄅㄆㄇ", "學校的 AI 目前沒有開啟。")
    assert sources == [] and "沒有找到相關段落" in answer


def test_offline_excerpt_is_short_and_drops_headings():
    text = "## 小標\n" + "\n".join(f"- 第 {i} 條規定，內容很長很長很長很長很長很長很長很長很長很長" for i in range(30))
    excerpt = assistant_service._excerpt(text)
    assert "##" not in excerpt and "小標" not in excerpt
    assert excerpt.endswith("……（完整內容請看來源）")
    assert len(excerpt) < assistant_service.OFFLINE_EXCERPT + 80


def test_admin_assistant_uses_local_sources_without_external_ai(app, monkeypatch):
    client = app.test_client()
    with app.app_context():
        admin_id = user(app, "admin").id
    with client.session_transaction() as session:
        session["user_id"] = admin_id
    def forbidden(*args, **kwargs):
        raise AssertionError("管理員的本機文件問答不得呼叫外部 AI")
    monkeypatch.setattr(assistant_service.gemini_client, "chat", forbidden)
    response = client.post("/assistant/ask", data={"message": "畢業門檻"})
    assert response.status_code == 200
    assert response.json["sources"]
    assert "本機" in response.json["answer"]
    assert "開啟資管科小助手" in client.get("/admin/dashboard").get_data(as_text=True)


def test_widget_shows_on_student_and_teacher_pages_only(app):
    student = app.test_client()
    student.post("/login", data={"username": "stu", "password": "pw"})
    teacher = app.test_client()
    teacher.post("/login", data={"username": "teacher", "password": "pw"})

    assert "data-assistant" in student.get("/student/dashboard").get_data(as_text=True)
    assert "data-assistant" in teacher.get("/teacher/dashboard").get_data(as_text=True)
    assert "data-assistant" not in app.test_client().get("/login").get_data(as_text=True)


def test_staff_assistant_uses_local_sources_without_sending_question_to_ai(app, monkeypatch):
    with app.app_context():
        staff = User(username="staff-assistant", display_name="科辦", role="staff")
        staff.set_password("pw")
        db.session.add(staff)
        db.session.commit()
    def forbidden(*args, **kwargs):
        raise AssertionError("科辦問答不得傳送到外部 AI")
    monkeypatch.setattr(assistant_service.gemini_client, "chat", forbidden)
    client = app.test_client()
    client.post("/login", data={"username": "staff-assistant", "password": "pw"})
    response = client.post("/assistant/ask", data={"message": "畢業門檻"})
    assert response.status_code == 200
    assert response.json["sources"]

def test_staff_pages_render_assistant(app):
    with app.app_context():
        staff = User(username="staff-page", display_name="科辦", role="staff")
        staff.set_password("pw")
        db.session.add(staff)
        db.session.commit()
    client = app.test_client()
    client.post("/login", data={"username": "staff-page", "password": "pw"})
    response = client.get("/staff/dashboard")
    assert response.status_code == 200
    assert "開啟資管科小助手" in response.get_data(as_text=True)


def test_teacher_summary_only_sends_anonymous_counts(app, monkeypatch):
    from app.services.teacher_ai_summary import summarize
    from app.services import ai_gateway
    seen = []
    def fake_generate(prompt, schema, documents=(), known=(), callers=None):  # 11-27 改走 ai_gateway
        seen.append(prompt)
        return {"text": "建議逐項核對資料。"}, "gemini"
    monkeypatch.setattr(ai_gateway, "generate_json", fake_generate)
    with app.app_context():
        students = [user(app, "stu")]
        for i in range(4):
            extra = User(username=f"synthetic-{i}", display_name=f"測試{i}", role="student")
            extra.set_password("pw")
            db.session.add(extra)
            students.append(extra)
        db.session.flush()
        result = summarize(students)
    assert result["mode"] == "ai"
    assert "111534100" not in seen[0]
    assert "stu" not in seen[0]
    assert "缺曠" not in seen[0]
    assert "建議逐項核對" in result["text"]


def test_teacher_summary_does_not_send_small_group_to_ai(app, monkeypatch):
    from app.services.teacher_ai_summary import summarize
    def forbidden(*args, **kwargs):
        raise AssertionError("small groups must not be sent")
    monkeypatch.setattr(assistant_service.gemini_client, "chat", forbidden)
    from app.services import ai_gateway
    monkeypatch.setattr(ai_gateway, "generate_json", forbidden)
    with app.app_context():
        result = summarize([user(app, "stu")])
    assert result["mode"] == "local"



def test_chat_without_tools_omits_empty_function_declarations(app, monkeypatch):
    from app.services import gemini_client
    seen = []
    def fake_post(body, api_key, opener, model=None):
        seen.append(body)
        return {"candidates": [{"content": {"parts": [{"text": "ok"}]}}]}
    monkeypatch.setattr(gemini_client, "_post", fake_post)
    with app.app_context():
        gemini_client.chat([{"role": "user", "parts": [{"text": "匿名總數"}]}], [], "摘要")
    assert "tools" not in seen[0]


def test_chat_preserves_nonempty_function_declarations(app, monkeypatch):
    from app.services import gemini_client
    seen = []
    def fake_post(body, api_key, opener, model=None):
        seen.append(body)
        return {"candidates": [{"content": {"parts": [{"text": "ok"}]}}]}
    monkeypatch.setattr(gemini_client, "_post", fake_post)
    with app.app_context():
        gemini_client.chat([], [{"name": "sample"}], "test")
    assert seen[0]["tools"] == [{"functionDeclarations": [{"name": "sample"}]}]


def _use_local_ai(app):
    """模擬公開站：AI 設定是本機 Ollama、沒有 Gemini 金鑰（11-27 老師看到「AI 不能執行」）。"""
    app.config.update(AI_ENABLED=True, AI_PROVIDER="ollama", AI_API_KEY="")


def test_assistant_uses_admin_ai_order_when_gemini_is_not_set(app, monkeypatch):
    from app.services import ai_gateway
    _use_local_ai(app)
    seen = []

    def fake_generate(prompt, schema, documents=(), known=(), callers=None):
        seen.append({"prompt": prompt, "known": list(known)})
        return {"answer": "依科上規定，畢業前要取得專業證照。"}, "ollama"

    def gemini_must_not_run(*args, **kwargs):
        raise AssertionError("沒有 Gemini 金鑰時不能呼叫 Gemini")

    monkeypatch.setattr(ai_gateway, "generate_json", fake_generate)
    monkeypatch.setattr(assistant_service.gemini_client, "chat", gemini_must_not_run)
    client = app.test_client()
    client.post("/login", data={"username": "stu", "password": "pw"})
    result = client.post("/assistant/ask", data={"message": "畢業門檻要幾張證照？", "history": "[]"}).get_json()

    assert "沒有開啟" not in result["answer"]
    assert "依科上規定，畢業前要取得專業證照" in result["answer"]
    assert any("畢業門檻" in s["title"] for s in result["sources"])
    assert result["steps"] == ["查你的資料", "查科上規定"]
    assert seen and "畢業門檻" in seen[0]["prompt"] and seen[0]["known"]  # 送出前會去識別化


def test_local_ai_assistant_sees_the_students_own_data(app, monkeypatch):
    """11-27 走查：沒有 Gemini 時，學生問「我的自傳還缺什麼」原本只查科上文件、答非所問。"""
    from app.services import ai_gateway
    _use_local_ai(app)
    seen = []
    monkeypatch.setattr(ai_gateway, "generate_json",
                        lambda prompt, schema, documents=(), known=(), callers=None:
                        (seen.append(prompt) or {"answer": "你已經有網頁設計丙級。"}, "ollama"))
    client = app.test_client()
    client.post("/login", data={"username": "stu", "password": "pw"})
    result = client.post("/assistant/ask", data={"message": "我有哪些證照？", "history": "[]"}).get_json()
    assert "網頁設計丙級" in seen[0] and "使用者的資料" in seen[0]
    assert "111534100" not in seen[0]  # 學號不送出
    assert "查你的資料" in result["steps"]


def test_local_ai_teacher_assistant_sees_class_with_student_codes(app, monkeypatch):
    from app.services import ai_gateway
    _use_local_ai(app)
    seen = []
    monkeypatch.setattr(ai_gateway, "generate_json",
                        lambda prompt, schema, documents=(), known=(), callers=None:
                        (seen.append(prompt) or {"answer": "學生代號1 還沒選目標校系。"}, "ollama"))
    client = app.test_client()
    client.post("/staff/login", data={"username": "teacher", "password": "pw"})
    result = client.post("/assistant/ask", data={"message": "我班上誰還沒選目標校系？", "history": "[]"}).get_json()
    assert "學生代號" in seen[0] and "111534100" not in seen[0] and "111534200" not in seen[0]
    assert "查本班學生" in result["steps"]
    assert "stu" in result["answer"]  # 學生代號換回本班學生的名字


def test_assistant_local_ai_failure_falls_back_to_quotes(app, monkeypatch):
    from app.services import ai_gateway
    from app.services.gemini_client import AIUnavailable
    _use_local_ai(app)

    def broken(*args, **kwargs):
        raise AIUnavailable("本機 AI 沒有回應。")

    monkeypatch.setattr(ai_gateway, "generate_json", broken)
    client = app.test_client()
    client.post("/login", data={"username": "stu", "password": "pw"})
    result = client.post("/assistant/ask", data={"message": "畢業門檻要幾張證照？", "history": "[]"}).get_json()

    assert "本機 AI 沒有回應" in result["answer"] and "原文節錄" in result["answer"]
    assert any("畢業門檻" in s["title"] for s in result["sources"])


def test_teacher_summary_uses_admin_ai_order(app, monkeypatch):
    from app.services import ai_gateway
    from app.services.teacher_ai_summary import summarize
    _use_local_ai(app)
    seen = []

    def fake_generate(prompt, schema, documents=(), known=(), callers=None):
        seen.append(prompt)
        return {"text": "建議逐項核對資料。"}, "ollama"

    monkeypatch.setattr(ai_gateway, "generate_json", fake_generate)
    with app.app_context():
        students = [user(app, "stu")]
        for i in range(4):
            extra = User(username=f"local-{i}", display_name=f"測試{i}", role="student")
            extra.set_password("pw")
            db.session.add(extra)
            students.append(extra)
        db.session.flush()
        result = summarize(students)
    assert result["mode"] == "ai" and "建議逐項核對" in result["text"]
    assert "111534100" not in seen[0] and "缺曠" not in seen[0]


@pytest.mark.parametrize("question, title_part", [
    ("轉科要怎麼辦？", "轉科"),
    ("重補修要怎麼選課？", "重補修"),
    ("畢業門檻是什麼？", "畢業門檻"),
])
def test_question_words_do_not_outrank_the_topic(question, title_part):
    """11-27 走查：「轉科要怎麼辦？」的「怎麼」吃到實習文件「怎麼填」的標題分數，轉科規定排到第 4。"""
    assert title_part in search(question, limit=1)[0]["title"]


def test_school_core_drops_whole_foundation_prefix():
    """12-02：法人全名「長庚學校財團法人長庚科技大學」原本被縮成「長庚長庚科技」，學生問長庚科大，小助手找不到。"""
    from app.services.assistant_service import _school_core
    assert _school_core("長庚學校財團法人長庚科技大學") == "長庚科技"
    assert _school_core("德育學校財團法人德育護理健康學院") == "德育護理健康"
    assert _school_core("國立臺北科技大學") == "臺北科技"
