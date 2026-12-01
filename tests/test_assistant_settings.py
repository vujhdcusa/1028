"""12-01 使用者：管理員要能調整小助手讀哪些資料，也要看得到系統送給 AI 什麼。資料僅為測試資料（合成）。"""
import pytest

from app import create_app
from app.extensions import db
from app.models import AuditLog, CredentialRecord, StudentProfile, User
from app.services import assistant_service, assistant_settings
from app.services.assistant_tools import tools_for


@pytest.fixture()
def app(tmp_path):
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True, "WTF_CSRF_ENABLED": False,
                      "TWO_FACTOR_REQUIRED": False, "ADMIN_TWO_FACTOR_REQUIRED": False, "UPLOAD_FOLDER": str(tmp_path)})
    with app.app_context():
        db.create_all()
        for username, role in (("adm", "admin"), ("tea", "teacher"), ("113534903", "student")):
            user = User(username=username, display_name=f"合成{username}", role=role)
            user.set_password("pw")
            db.session.add(user)
        db.session.flush()
        stu = User.query.filter_by(username="113534903").one()
        db.session.add(StudentProfile(user_id=stu.id, student_no="113534903", class_name="資管科三甲", admission_year=113))
        db.session.add(CredentialRecord(student_id=stu.id, credential_name="電腦軟體應用丙級", level="丙級",
                                        issuing_organization="勞動部", confirmation_status="confirmed"))
        db.session.commit()
    return app


def login(app, username):
    client = app.test_client()
    client.post("/login", data={"username": username, "password": "pw"})
    return client


def all_on_except(*off_names):
    """表單送出的「打勾＝開著」清單：除了 off_names 都打勾。"""
    from app.services.assistant_tools import STUDENT_TOOLS, TEACHER_TOOLS
    return {"on_student": [n for n in STUDENT_TOOLS if n not in off_names],
            "on_teacher": [n for n in TEACHER_TOOLS if n not in off_names]}


def test_default_is_everything_on(app):
    with app.app_context():
        assert assistant_settings.disabled() == {"student": set(), "teacher": set()}
        student = User.query.filter_by(username="113534903").one()
        assert "check_my_autobiography" in tools_for(student)


def test_admin_turns_off_a_tool_for_students_only(app):
    client = login(app, "adm")
    html = client.post("/admin/ai-assistant", data=all_on_except("check_my_autobiography")).get_data(as_text=True)
    assert "已儲存" in html
    with app.app_context():
        student = User.query.filter_by(username="113534903").one()
        teacher = User.query.filter_by(username="tea").one()
        assert "check_my_autobiography" not in tools_for(student)
        assert "get_my_overview" in tools_for(student)
        assert "check_student_autobiography" in tools_for(teacher)  # 導師端分開設定，不受影響
        # 小助手的開場說明要告訴 AI 哪些不能查
        assert "自傳一致性檢查" in assistant_service.system_instruction(student)
        log = AuditLog.query.filter_by(action=assistant_settings.SAVE_ACTION).one()
        assert log.detail_json["to"]["student"] == ["check_my_autobiography"]
    # 再存一次一樣的，不會多寫紀錄
    assert "沒有任何變動" in client.post("/admin/ai-assistant", data=all_on_except("check_my_autobiography")).get_data(as_text=True)
    with app.app_context():
        assert AuditLog.query.filter_by(action=assistant_settings.SAVE_ACTION).count() == 1
    # 頁面上那一格不打勾
    page = client.get("/admin/ai-assistant").get_data(as_text=True)
    box = page.split('data-switch="student-check_my_autobiography"', 1)[1].split(">", 1)[0]
    assert "checked" not in box


def test_department_rules_cannot_be_turned_off(app):
    client = login(app, "adm")
    client.post("/admin/ai-assistant", data={"on_student": [], "on_teacher": []})  # 全部取消
    with app.app_context():
        student = User.query.filter_by(username="113534903").one()
        assert list(tools_for(student)) == ["search_department_rules"]
    assert "不能關" in client.get("/admin/ai-assistant").get_data(as_text=True)


def test_turning_off_overview_also_stops_direct_graduation_answer(app):
    login(app, "adm").post("/admin/ai-assistant", data=all_on_except("get_my_overview"))
    with app.app_context():
        student = User.query.filter_by(username="113534903").one()
        seen = {}

        def chat(contents, tools, instruction):
            seen["tools"] = [t["name"] for t in tools]
            return {"role": "model", "parts": [{"text": "小助手目前不能查你的資料，請到「畢業門檻」頁看。"}]}

        result = assistant_service.ask(student, "我畢業還差什麼？", chat=chat)
        assert result["steps"] != ["查你的畢業門檻"]
        assert "get_my_overview" not in seen["tools"]


def test_student_sees_each_step_and_exact_text_sent_to_local_ai(app):
    """12-01 使用者：學生問問題時要看到一步一步的過程，以及實際送給 AI 的全文（本機 AI 路徑，不呼叫 AI）。
    （原本用「我報北商資管還缺什麼？」，這句後來改由系統直接整理校系資料回答，所以換一句會交給 AI 的。）"""
    app.config.update(AI_ENABLED=True, AI_PROVIDER="ollama")
    client = login(app, "113534903")
    result = client.post("/assistant/process", data={"message": "我接下來可以做什麼？", "page": "首頁"}).get_json()
    titles = [s["title"] for s in result["steps"]]
    assert result["ai"] is True
    assert titles[:3] == ["收到問題", "判斷問題種類", "選擇 AI"]
    assert "查使用者的資料（查你的資料）" in titles and "組成送給 AI 的全文" in titles
    assert not any(t.startswith("送給 AI") for t in titles)  # 這一步由畫面邊等邊計秒
    data = next(s for s in result["steps"] if s["title"] == "查使用者的資料（查你的資料）")["detail"]
    assert "電腦軟體應用丙級" in data and "graduation_status" in data
    sent = next(s for s in result["steps"] if s["title"] == "組成送給 AI 的全文")["detail"]
    assert sent.startswith("你是資管科學習歷程系統的小助手") and "問題：我接下來可以做什麼？" in sent
    assert "113534903" not in sent and "合成113534903" not in sent  # 送出的全文已遮蔽學號、姓名


def test_process_text_is_exactly_what_ask_sends(app):
    """畫面上「送給 AI 的全文」和 ask() 真的送給本機 AI 的必須一字不差。"""
    from app.services import ai_gateway
    app.config.update(AI_ENABLED=True, AI_PROVIDER="ollama")
    client = login(app, "113534903")
    shown = next(s for s in client.post("/assistant/process", data={"message": "重修要怎麼選課？"}).get_json()["steps"]
                 if s["title"] == "組成送給 AI 的全文")["detail"]
    sent = {}
    original = ai_gateway.CALLERS["ollama"]
    ai_gateway.CALLERS["ollama"] = lambda text, schema: sent.setdefault("text", text) and {"answer": "假的回答"}
    try:
        answer = client.post("/assistant/ask", data={"message": "重修要怎麼選課？", "history": "[]"}).get_json()
    finally:
        ai_gateway.CALLERS["ollama"] = original
    assert answer["answer"] == "假的回答"
    assert shown.split("\n\n（另外要求 AI")[0] == sent["text"]


def test_process_for_direct_answer_has_no_ai_step(app):
    client = login(app, "113534903")
    result = client.post("/assistant/process", data={"message": "我畢業還差什麼？"}).get_json()
    assert result["ai"] is False
    assert [s["title"] for s in result["steps"]] == ["收到問題", "判斷問題種類", "查畢業門檻（系統計算）"]


def test_process_respects_switches_and_roles(app):
    app.config.update(AI_ENABLED=True, AI_PROVIDER="ollama")
    login(app, "adm").post("/admin/ai-assistant", data=all_on_except("get_my_overview"))
    step = next(s for s in login(app, "113534903").post("/assistant/process", data={"message": "重修要怎麼選課？"})
                .get_json()["steps"] if s["title"].startswith("查使用者的資料"))
    assert "關掉" in step["summary"] and not step["detail"]
    assert login(app, "adm").post("/assistant/process", data={"message": "重修"}).status_code == 403
    # 實習履歷頁的家庭生活另有流程：不給步驟，畫面照舊
    assert login(app, "113534903").post("/assistant/process", data={"message": "我家有四個人", "page": "實習履歷"}).get_json()["steps"] == []


def test_widget_has_process_endpoint_for_students_only(app):
    assert "data-process-endpoint" in login(app, "113534903").get("/student/dashboard").get_data(as_text=True)
