"""G-F8：AI 功能被管理員關掉時，學生端入口直接隱藏或寫「管理員已關閉這項 AI 功能」，不是按下去才告訴學生。
僅為測試資料（合成）。"""
import pytest
from flask import render_template_string

from app.extensions import db
from app.models import AgentTask, LearningProfileOutput, Portfolio, User
from app.services import ai_catalog, gemini_client, ollama_client
from app.services.gemini_client import AIUnavailable
from tests.test_autobiography import ANSWERS, app, choose_target, login, program  # noqa: F401  (app 是 fixture)

OFF = "管理員已關閉這項 AI 功能"


@pytest.fixture()
def spies(monkeypatch):
    calls = []

    def make(name):
        def spy(*args, **kwargs):
            calls.append(name)
            raise AIUnavailable("測試用：AI 不可用")
        return spy

    from app.services import ai_gateway
    monkeypatch.setattr(ai_gateway, "CALLERS", {name: make(name) for name in ai_gateway.PROVIDERS})
    monkeypatch.setattr(gemini_client, "chat", make("chat"))
    monkeypatch.setattr(ollama_client, "generate_json", make("ollama"))
    return calls


def flip(app, key, on):
    with app.app_context():
        admin = User.query.filter_by(username="gadmin").first()
        if admin is None:
            admin = User(username="gadmin", display_name="合成管理員", role="admin")
            admin.set_password("pw")
            db.session.add(admin)
            db.session.commit()
        ai_catalog.save_enabled(key, on, admin)
        db.session.commit()


def make_portfolio(app, category):
    with app.app_context():
        stu = User.query.filter_by(username="stu").one()
        item = Portfolio(student_id=stu.id, title=f"測試{category}", category=category, school_year=3, status="draft")
        db.session.add(item)
        db.session.commit()
        return item.id


def test_ai_on_is_available_to_templates(app):
    with app.test_request_context():
        assert render_template_string('{{ ai_on("record_summary") }}') == "True"
    flip(app, "record_summary", False)
    with app.test_request_context():
        assert render_template_string('{{ ai_on("record_summary") }}') == "False"
        assert render_template_string('{{ ai_on("project_analyze") }}') == "True"


@pytest.mark.parametrize("category,key,button", [("project", "project_analyze", "請小助手分析"),
                                                  ("internship", "record_summary", "請 AI 整理"),
                                                  ("coursework", "record_summary", "請 AI 整理")])
def test_portfolio_page_hides_ai_entry_and_direct_urls_do_not_crash(app, spies, category, key, button):
    pid = make_portfolio(app, category)
    client = login(app)
    page = f"/student/portfolio/{pid}/edit"
    assert button in client.get(page).get_data(as_text=True)
    flip(app, key, False)
    html = client.get(page).get_data(as_text=True)
    assert f">{button}<" not in html and OFF in html
    path = "analyze" if key == "project_analyze" else "summarize"
    assert client.get(f"/student/portfolio/{pid}/{path}").status_code == 200
    posted = client.post(f"/student/portfolio/{pid}/{path}", data={})
    assert posted.status_code == 200 and spies == []
    flip(app, key, True)
    assert button in client.get(page).get_data(as_text=True)


def test_autobiography_page_and_generate_use_template_when_off(app, spies):
    app.config.update(AUTOBIOGRAPHY_AI_PROVIDER="ollama", AI_ENABLED=True)
    client = login(app)
    choose_target(app, client)
    assert "請 AI 寫草稿" in client.get("/student/autobiography").get_data(as_text=True)
    flip(app, "autobiography_draft", False)
    html = client.get("/student/autobiography").get_data(as_text=True)
    assert "請 AI 寫草稿" not in html and OFF in html
    response = client.post("/student/autobiography/generate", data={"program_id": program(app), **ANSWERS})
    assert response.status_code == 302 and spies == []
    with app.app_context():
        assert LearningProfileOutput.query.filter_by(output_type="autobiography_ai").one().content_json["provider"] == "demo"
    flip(app, "autobiography_draft", True)
    assert OFF not in client.get("/student/autobiography").get_data(as_text=True)  # 重新開啟後恢復（已有草稿，按鈕文字會變）


def test_assistant_panel_says_closed_when_off(app):
    client = login(app)
    html = client.get("/student/dashboard").get_data(as_text=True)
    assert "data-assistant" in html and "data-assistant-closed" not in html
    flip(app, "assistant_chat", False)
    html = client.get("/student/dashboard").get_data(as_text=True)
    assert "data-assistant-closed" in html and OFF in html
    flip(app, "assistant_chat", True)
    assert "data-assistant-closed" not in client.get("/student/dashboard").get_data(as_text=True)


def test_agent_entry_hidden_and_direct_post_returns_to_matching(app, spies):
    client = login(app)
    assert 'action="/student/agent/advise"' in client.get("/student/matching").get_data(as_text=True)
    flip(app, "student_agent", False)
    html = client.get("/student/matching").get_data(as_text=True)
    assert 'action="/student/agent/advise"' not in html and OFF in html
    response = client.post("/student/agent/advise")
    assert response.status_code == 302 and "/student/matching" in response.headers["Location"]
    assert OFF in client.get("/student/matching").get_data(as_text=True)
    with app.app_context():
        assert AgentTask.query.filter_by(task_type="agent_advisor").count() == 0
    assert spies == []
    flip(app, "student_agent", True)
    assert client.post("/student/agent/advise").status_code == 302
    with app.app_context():
        assert AgentTask.query.filter_by(task_type="agent_advisor").count() == 1


def test_award_page_says_ai_classification_is_closed(app):
    client = login(app)
    assert OFF not in client.get("/student/award-records").get_data(as_text=True)
    flip(app, "award_classify", False)
    assert OFF in client.get("/student/award-records").get_data(as_text=True)


# ---------- G-F9：自傳小助手改寫 ----------

def _draft_id(app, client):
    choose_target(app, client)
    client.post("/student/autobiography/generate", data={"program_id": program(app), **ANSWERS})
    with app.app_context():
        return LearningProfileOutput.query.filter_by(output_type="autobiography_ai").one().id


def test_assistant_rewrite_entry_hidden_and_direct_call_safe_when_off(app, spies):
    client = login(app)
    draft = _draft_id(app, client)
    page = f"/student/autobiography?program_id={program(app)}"
    assert 'id="btn-open-assistant"' in client.get(page).get_data(as_text=True)
    flip(app, "autobiography_assistant", False)
    html = client.get(page).get_data(as_text=True)
    assert 'id="btn-open-assistant"' not in html and OFF in html
    url = f"/student/autobiography/{draft}/assistant-rewrite"
    ajax = client.post(url, json={"paragraph": 0, "start": 0, "end": 3})
    assert ajax.status_code == 200 and ajax.get_json()["ok"] is False and OFF in ajax.get_json()["error"]
    form = client.post(url, data={"paragraph": 0, "start": 0, "end": 3})
    assert form.status_code == 302 and spies == []
    assert OFF in client.get(form.headers["Location"]).get_data(as_text=True)
    flip(app, "autobiography_assistant", True)
    assert 'id="btn-open-assistant"' in client.get(page).get_data(as_text=True)


def test_autobiography_generate_reaches_ai_when_on(app, spies):
    app.config.update(AUTOBIOGRAPHY_AI_PROVIDER="ollama", AI_ENABLED=True)
    client = login(app)
    choose_target(app, client)
    client.post("/student/autobiography/generate", data={"program_id": program(app), **ANSWERS})
    assert "ollama" in spies  # 開啟時真的打到呼叫點
