"""G 批第 1 輪修正（G-F1、F2、F3、F5、F6、F7）。僅為測試資料（合成）。"""
from types import SimpleNamespace

import pytest

from app import create_app
from app.extensions import db
from app.models import AgentTask, AuditLog, StudentProfile, SystemSetting, User
from app.services import (agent_advisor, agent_engine, agent_patrol, ai_catalog, ai_gateway, ai_quota_service,
                          ai_run_log, autobiography_batch, autobiography_service, gemini_client)
from app.services import admission_agent_service as admission
from app.services.gemini_client import AIUnavailable


@pytest.fixture()
def app(tmp_path):
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True, "WTF_CSRF_ENABLED": False,
                      "UPLOAD_FOLDER": str(tmp_path), "AGENT_SOURCE_FOLDER": str(tmp_path / "agent"),
                      "AI_ENABLED": True, "AI_PROVIDER": "gemini", "AI_API_KEY": "test-key",
                      "TWO_FACTOR_REQUIRED": False, "ADMIN_TWO_FACTOR_REQUIRED": False})
    with app.app_context():
        db.create_all()
        for username, role in (("adm", "admin"), ("113534905", "student")):
            user = User(username=username, display_name=f"合成{username}", role=role)
            user.set_password("pw")
            db.session.add(user)
        db.session.flush()
        stu = User.query.filter_by(username="113534905").one()
        db.session.add(StudentProfile(user_id=stu.id, student_no="113534905", class_name="資管科三甲", admission_year=113))
        db.session.commit()
        yield app


def user(name):
    return User.query.filter_by(username=name).one()


def flip(key, on):
    ai_catalog.save_enabled(key, on, user("adm"))
    db.session.commit()


class Spy:
    """記下被呼叫幾次；raises 有值就丟 AIUnavailable，讓呼叫端照「AI 不能用」走。"""

    def __init__(self, result=None, raises=True):
        self.calls, self.result, self.raises = [], result, raises

    def __call__(self, *args, **kwargs):
        self.calls.append(args)
        if self.result is not None:
            return self.result
        raise AIUnavailable("測試用：AI 不可用")


# ---------- G-F1：學生的升學 Agent 有自己的開關 ----------

def test_student_agent_is_its_own_block_in_student_group():
    item = ai_catalog.get_item("student_agent")
    assert item and item["group"] == "student" and "升學 Agent" in item["name"]
    assert ai_catalog.switchable("student_agent")
    assert "app/services/agent_advisor.py:advisor_decider" in item["calls"]


def test_pick_decider_follows_the_callers_own_switch(app):
    fake_chat = lambda *a, **k: {"parts": [{"text": "好"}]}
    flip("student_agent", False)
    assert agent_engine.pick_decider("x", chat=fake_chat, feature="student_agent") is None
    assert agent_engine.pick_decider("x", chat=fake_chat) is not None  # 背景巡檢看 agent_patrol，不受學生的開關影響
    flip("student_agent", True)
    flip("agent_patrol", False)
    assert agent_engine.pick_decider("x", chat=fake_chat) is None
    assert agent_engine.pick_decider("x", chat=fake_chat, feature="student_agent") is not None


def test_gateway_decider_checks_the_callers_switch(app, monkeypatch):
    spy = Spy(result=({"finish": "好"}, "ollama"))
    monkeypatch.setattr(ai_gateway, "generate_json", spy)
    decider = agent_engine.GatewayDecider("x", feature="student_agent")
    flip("agent_patrol", False)  # 巡檢關閉不影響學生的規劃
    assert decider("目標", [], []) == {"finish": "好"} and len(spy.calls) == 1
    flip("student_agent", False)
    with pytest.raises(AIUnavailable):
        decider("目標", [], [])
    assert len(spy.calls) == 1


def test_run_advisor_does_not_call_ai_when_student_agent_off(app, monkeypatch):
    chat = Spy(result={"parts": [{"text": "規劃完成"}]})
    monkeypatch.setattr(gemini_client, "chat", chat)
    student = user("113534905")
    flip("agent_patrol", False)  # 巡檢關著，學生的 Agent 仍可用
    agent_advisor.run_advisor(student)
    assert len(chat.calls) >= 1
    chat.calls.clear()
    flip("student_agent", False)
    result = agent_advisor.run_advisor(student)
    assert chat.calls == []
    assert [step["tool"] for step in result["steps"]][:2] == ["rank_programs", "list_my_targets"]  # 固定流程
    flip("student_agent", True)
    agent_advisor.run_advisor(student)
    assert len(chat.calls) >= 1


def test_run_patrol_does_not_call_ai_when_agent_patrol_off(app, monkeypatch):
    chat = Spy(result={"parts": [{"text": "巡檢完成"}]})
    monkeypatch.setattr(gemini_client, "chat", chat)
    monkeypatch.setattr(admission, "search_web", Spy())
    flip("agent_patrol", False)
    agent_patrol.run_patrol(user("adm"), fetch=lambda url: (b"x", "application/pdf"))
    assert chat.calls == []


# ---------- G-F2：網路搜尋跟著「升學簡章 Agent」的開關 ----------

def test_discover_sources_never_searches_when_admission_agent_off(app, monkeypatch):
    search = Spy(result={"sources": []})
    monkeypatch.setattr(admission, "search_web", search)
    flip("admission_agent", False)
    task = admission.discover_sources(user("adm"))
    assert search.calls == [] and task.status == "succeeded"
    assert "只用既有的來源" in str(task.result_json) and ai_gateway.DISABLED in str(task.result_json)
    task = admission.discover_sources(user("adm"), search=search)  # 就算換了搜尋函式也一樣
    assert search.calls == []
    flip("admission_agent", True)
    admission.discover_sources(user("adm"), queries=["q"], search=search)
    assert len(search.calls) == 1


def test_patrol_search_tool_is_skipped_when_admission_agent_off(app, monkeypatch):
    search = Spy(result={"sources": []})
    flip("admission_agent", False)
    agent_patrol.run_patrol(user("adm"), decide=None, search=search, fetch=lambda url: (b"x", "application/pdf"))
    assert search.calls == []
    flip("admission_agent", True)
    agent_patrol.run_patrol(user("adm"), decide=None, search=search, fetch=lambda url: (b"x", "application/pdf"))
    assert len(search.calls) >= 1


def test_overview_says_admission_agent_searches_the_web_with_gemini(app):
    client = app.test_client()
    client.post("/login", data={"username": "adm", "password": "pw"})
    html = client.get("/admin/ai-overview").get_data(as_text=True)
    block = html.split('data-ai-item="admission_agent"', 1)[1].split("</li>", 1)[0]
    assert "Gemini" in block and "搜尋網頁" in block


# ---------- G-F3：自傳關閉時不扣學校額度 ----------

def _fake_draft(monkeypatch):
    consume = Spy(result=True)
    monkeypatch.setattr(ai_quota_service, "consume", consume)
    monkeypatch.setattr(autobiography_service, "own_words_problem", lambda program, answers: None)
    monkeypatch.setattr(autobiography_service, "ollama_ready", lambda: False)
    monkeypatch.setattr(autobiography_service, "generate_draft",
                        lambda student, program, answers, generate=None, auto=False: SimpleNamespace(
                            id=1, content_json={"provider": "demo"}))
    return consume


def test_batch_does_not_consume_quota_when_autobiography_off(app, monkeypatch):
    consume = _fake_draft(monkeypatch)
    monkeypatch.setattr(autobiography_batch, "collect_answers", lambda student, program: {})
    monkeypatch.setattr(autobiography_batch, "ai_ready", lambda: True)
    student, program = user("113534905"), SimpleNamespace(id=1)
    flip("autobiography_draft", False)
    assert autobiography_batch._run_one(student, program)[0] == autobiography_batch.DONE
    assert consume.calls == []
    flip("autobiography_draft", True)
    autobiography_batch._run_one(student, program)
    assert len(consume.calls) == 1


def test_advisor_draft_tool_does_not_consume_quota_when_autobiography_off(app, monkeypatch):
    consume = _fake_draft(monkeypatch)
    program = SimpleNamespace(id=7, school_name="某校", department_name="某系")
    monkeypatch.setattr(agent_advisor.student_rules, "autobiography_block_reason", lambda student: None)
    monkeypatch.setattr(agent_advisor, "_targets", lambda student: [program])
    monkeypatch.setattr(agent_advisor, "_latest_answers", lambda student: {"a": "b"})
    monkeypatch.setattr(agent_advisor, "ai_ready", lambda: True)
    monkeypatch.setattr(agent_advisor.autobiography_service, "version_of", lambda output: 1)
    tools = {tool.name: tool for tool in agent_advisor._tools(user("113534905"), None)}
    flip("autobiography_draft", False)
    tools["draft_autobiography"].run(program_id="7")
    assert consume.calls == []
    flip("autobiography_draft", True)
    tools["draft_autobiography"].run(program_id="7")
    assert len(consume.calls) == 1


# ---------- G-F5：簡章擷取關閉時的訊息 ----------

def test_extract_programs_reports_disabled_message(app):
    from app.models import PublicSource, PublicSourceChange
    from tests.test_admission_agent import fake_fetch, make_source
    source_id = make_source(app)
    admission.check_source(db.session.get(PublicSource, source_id), user("adm"), fetch=fake_fetch(b"%PDF v1"))
    flip("admission_agent", False)
    task = admission.extract_programs(PublicSourceChange.query.one(), user("adm"))
    assert task.status == "failed" and task.error_message == ai_gateway.DISABLED
    assert "AI 沒有開啟" not in task.error_message


# ---------- G-F6：用量數字的口徑 ----------

def test_usage_month_excludes_ocr_and_is_labeled_30_days(app, monkeypatch):
    sections = [{"key": "transcript", "total": 5, "runs": []}, {"key": "autobiography", "total": 2, "runs": []},
                {"key": "brochure", "total": 1, "runs": []}]
    monkeypatch.setattr(ai_run_log, "summary", lambda *a, **k: sections)
    assert ai_catalog.usage_month()["total"] == 3  # OCR 不是 AI，不算
    client = app.test_client()
    client.post("/login", data={"username": "adm", "password": "pw"})
    html = client.get("/admin/ai-overview").get_data(as_text=True)
    assert "近 30 天用量與額度" in html and "本月" not in html


def test_shared_brochure_counts_are_marked_as_combined(app):
    client = app.test_client()
    client.post("/login", data={"username": "adm", "password": "pw"})
    html = client.get("/admin/ai-overview").get_data(as_text=True)
    for key in ("admission_agent", "agent_patrol"):
        block = html.split(f'data-ai-item="{key}"', 1)[1].split("</li>", 1)[0]
        assert "兩者合計" in block
    block = html.split('data-ai-item="record_summary"', 1)[1].split("</li>", 1)[0]
    assert "兩者合計" not in block


# ---------- G-F7：讀開關不影響呼叫端的交易 ----------

def test_enabled_does_not_autoflush_or_rollback_callers_pending_changes(app):
    pending = User(username="pending-user", display_name="待存", role="student")  # 缺少必要欄位：一 flush 就會出錯
    pending.password_hash = None
    db.session.add(pending)
    assert ai_catalog.enabled("record_summary") is True
    assert pending in db.session.new  # 沒被 flush、也沒被 rollback 丟掉


def test_enabled_on_database_error_returns_true_without_rollback(app, monkeypatch):
    from sqlalchemy.exc import OperationalError

    class Broken:
        def filter_by(self, **kwargs):
            raise OperationalError("select", {}, Exception("壞掉"))

    marker = SystemSetting(key="keep-me", value="1")
    db.session.add(marker)
    monkeypatch.setattr(SystemSetting, "query", Broken())
    assert ai_catalog.enabled("record_summary") is True
    assert marker in db.session.new
