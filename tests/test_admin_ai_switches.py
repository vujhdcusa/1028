"""G9：AI 總覽每一塊的開關。關閉後入口改走替代做法、不出 500；重新開啟恢復；只有管理員能切換。僅為測試資料（合成）。"""
import re

import pytest

from app import create_app
from app.extensions import db
from app.models import AuditLog, StudentProfile, SystemSetting, User
from app.services import ai_catalog, ai_gateway
from app.services.gemini_client import AIUnavailable

KEYS = [item["key"] for item in ai_catalog.ITEMS if ai_catalog.switchable(item["key"])]


@pytest.fixture()
def app(tmp_path):
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True, "WTF_CSRF_ENABLED": False,
                      "TWO_FACTOR_REQUIRED": False, "ADMIN_TWO_FACTOR_REQUIRED": False,
                      "AI_ENABLED": True, "AI_PROVIDER": "ollama", "UPLOAD_FOLDER": str(tmp_path)})
    with app.app_context():
        db.create_all()
        for username, role, title in (("adm", "admin", None), ("chief", "staff", "主任"), ("tea", "teacher", None),
                                      ("113534904", "student", None)):
            user = User(username=username, display_name=f"合成{username}", role=role, job_title=title)
            user.set_password("pw")
            db.session.add(user)
        db.session.flush()
        stu = User.query.filter_by(username="113534904").one()
        db.session.add(StudentProfile(user_id=stu.id, student_no="113534904", class_name="資管科三甲", admission_year=113))
        db.session.commit()
    return app


def login(app, username):
    client = app.test_client()
    client.post("/login", data={"username": username, "password": "pw"})
    return client


def set_switch(client, key, on):
    return client.post(f"/admin/ai-overview/switch/{key}", data={"enabled": "1" if on else "0"})


# ---------- 切換本身 ----------

def test_default_is_on_and_toggle_writes_setting_and_audit(app):
    admin = login(app, "adm")
    with app.app_context():
        assert all(ai_catalog.enabled(key) for key in KEYS)
    assert set_switch(admin, "record_summary", False).status_code == 302
    with app.app_context():
        assert ai_catalog.enabled("record_summary") is False and ai_catalog.enabled("project_analyze") is True
        assert SystemSetting.query.filter_by(key="ai_feature_record_summary").one().value == "0"
        log = AuditLog.query.filter_by(action="ai.feature_switch").one()
        assert log.detail_json == {"feature": "record_summary", "from": True, "to": False}
    set_switch(admin, "record_summary", True)
    with app.app_context():
        assert ai_catalog.enabled("record_summary") is True
        assert AuditLog.query.filter_by(action="ai.feature_switch").count() == 2


def test_database_error_counts_as_on(app):
    with app.app_context():
        SystemSetting.__table__.drop(db.engine)
        assert all(ai_catalog.enabled(key) for key in KEYS)  # 出錯當開啟，免得整站 AI 一起失效


def test_only_admin_can_switch(app):
    for username in ("113534904", "chief", "tea"):
        assert set_switch(login(app, username), "record_summary", False).status_code == 403
    assert app.test_client().post("/admin/ai-overview/switch/record_summary", data={"enabled": "0"}).status_code in (401, 302)
    with app.app_context():
        assert ai_catalog.enabled("record_summary") is True
    assert set_switch(login(app, "adm"), "no_such_feature", False).status_code == 404
    assert set_switch(login(app, "adm"), "security_check", False).status_code == 404  # 不呼叫 AI 的項目沒有開關


def test_overview_shows_switch_label_confirm_and_dims_off_brick(app):
    admin = login(app, "adm")
    html = admin.get("/admin/ai-overview").get_data(as_text=True)
    assert html.count('role="switch"') == len(KEYS)
    block = html.split('data-ai-item="autobiography_draft"', 1)[1].split("</li>", 1)[0]
    assert "幫學生擬自傳草稿：開啟中" in block and "data-confirm-off" in block
    set_switch(admin, "autobiography_draft", False)
    html = admin.get("/admin/ai-overview").get_data(as_text=True)
    block = html.split('id="brick-autobiography_draft"', 1)[1].split("</li>", 1)[0]
    assert "已關閉" in block and "管理員已關閉這項 AI 功能" in block and "data-confirm-off" not in block
    assert re.search(r'brick--off"[^>]*id="brick-autobiography_draft"', html) or "brick--off" in html.split('id="brick-autobiography_draft"')[0][-200:]
    set_switch(admin, "autobiography_draft", True)
    assert "brick--off" not in admin.get("/admin/ai-overview").get_data(as_text=True)


# ---------- 每個功能：關閉後擋住、不出 500、重新開啟恢復 ----------

def fake_callers():
    return {"ollama": lambda text, schema: {"text": "AI 回答", "answer": "AI 回答"}}


@pytest.mark.parametrize("key", KEYS)
def test_each_feature_blocks_when_off_and_recovers_when_on(app, key):
    admin = login(app, "adm")
    with app.app_context():
        # 開啟：可以呼叫
        assert ai_gateway.ready(key) is True
        result, used = ai_gateway.generate_json("p", {}, callers=fake_callers(), feature=key)
        assert used == "ollama"
    set_switch(admin, key, False)
    with app.app_context():
        # 關閉：入口判斷為「不能用」，直接呼叫只丟 AIUnavailable（各功能都已處理成替代做法），不是 500
        assert ai_gateway.ready(key) is False
        with pytest.raises(AIUnavailable) as raised:
            ai_gateway.generate_json("p", {}, callers=fake_callers(), feature=key)
        assert "管理員已關閉這項 AI 功能" in str(raised.value)
    assert admin.get("/admin/ai-overview").status_code == 200
    set_switch(admin, key, True)
    with app.app_context():
        assert ai_gateway.ready(key) is True
        assert ai_gateway.generate_json("p", {}, callers=fake_callers(), feature=key)[1] == "ollama"


@pytest.mark.parametrize("key", KEYS)
def test_each_switchable_feature_is_guarded_in_its_code(key):
    """每個有開關的功能，程式碼裡都要有用這個代號檢查（新增功能忘了接線會失敗）。"""
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    item = ai_catalog.get_item(key)
    sources = "".join((root / rel).read_text(encoding="utf-8") for rel in item["modules"])
    assert f'"{key}"' in sources, f"{key} 沒有在 {item['modules']} 裡檢查開關"


# ---------- 各入口的實際行為 ----------

def test_assistant_chat_falls_back_to_offline_answer(app):
    from app.services import assistant_service
    set_switch(login(app, "adm"), "assistant_chat", False)
    with app.app_context():
        user = User.query.filter_by(username="113534904").one()
        reply = assistant_service.ask(user, "畢業門檻")
        assert "管理員已關閉這項 AI 功能" in reply["answer"] and reply["steps"] == ["查科上規定"]


def test_autobiography_rewrite_uses_rules_when_off(app):
    from app.services import autobiography_assistant_service as service
    calls = []
    fakes = {"ollama": lambda text, schema: calls.append(1) or {"rewritten": "AI 改寫"}}
    with app.app_context():
        assert service.generate_rewrite("我很喜歡寫程式", callers=fakes) == "AI 改寫"
    set_switch(login(app, "adm"), "autobiography_assistant", False)
    calls.clear()
    with app.app_context():
        text = service.generate_rewrite("我很喜歡寫程式", callers=fakes)
        assert calls == [] and text and text != "AI 改寫"  # 沒有呼叫 AI，走規則改寫


def test_award_extract_rows_tells_manual_entry_when_off(app, tmp_path):
    from app.services import award_record_service
    tmp_path.mkdir(parents=True, exist_ok=True)
    path = tmp_path / "x.pdf"
    path.write_bytes(b"%PDF-1.4 test")
    set_switch(login(app, "adm"), "award_classify", False)
    with app.app_context():
        rows, warnings = award_record_service.extract_rows(str(path), "x.pdf", ())
    assert rows == [] and "管理員已關閉這項 AI 功能" in warnings[0] and "自己" in warnings[0]


def test_agent_decider_falls_back_to_fixed_plan_when_off(app):
    from app.services import agent_engine
    with app.app_context():
        assert agent_engine.pick_decider("x", chat=lambda *a, **k: None) is not None
    set_switch(login(app, "adm"), "agent_patrol", False)
    with app.app_context():
        assert agent_engine.pick_decider("x", chat=lambda *a, **k: None) is None


def test_teacher_summary_stays_local_when_off(app):
    from app.services import teacher_ai_summary
    set_switch(login(app, "adm"), "teacher_summary", False)
    with app.app_context():
        students = [User.query.filter_by(username="113534904").one()] * 1
        assert teacher_ai_summary.summarize(students)["mode"] != "ai"


def test_data_is_never_deleted_by_switching(app):
    admin = login(app, "adm")
    for key in KEYS:
        set_switch(admin, key, False)
    for key in KEYS:
        set_switch(admin, key, True)
    with app.app_context():
        assert User.query.count() == 4
        assert AuditLog.query.filter_by(action="ai.feature_switch").count() == len(KEYS) * 2
