"""Agent 組織圖的派工：單選、多選、全選；一個一個查；壞掉、額度用完、停止都不能連累別人。全部用假 Agent，不連 AI、不上網。"""
import threading
import time

import pytest

from app import create_app
from app.extensions import db
from app.models import AgentTask, AuditLog, User
from app.services import agent_dispatch, agent_org, ai_catalog, ai_gateway
from app.services.admission_channel_agents import CHANNELS
from tests.mobile_browser import browser, open_page  # noqa: F401（browser 是 fixture）

ALL = list(agent_dispatch.AGENTS)


@pytest.fixture()
def app(tmp_path, monkeypatch):
    app = create_app({"SQLALCHEMY_DATABASE_URI": f"sqlite:///{(tmp_path / 'test.db').as_posix()}", "TESTING": True,
                      "WTF_CSRF_ENABLED": False, "TWO_FACTOR_REQUIRED": False, "ADMIN_TWO_FACTOR_REQUIRED": False,
                      "UPLOAD_FOLDER": str(tmp_path)})
    with app.app_context():
        db.create_all()
        for username, role in (("adm", "admin"), ("sta", "staff"), ("113534903", "student")):
            user = User(username=username, display_name=f"合成{username}", role=role)
            user.set_password("pw")
            db.session.add(user)
        db.session.commit()
    monkeypatch.setattr(ai_gateway, "ready", lambda feature=None: True)
    monkeypatch.setattr("app.routes.admin.ai_gateway_ready", lambda feature=None: True)
    return app


@pytest.fixture()
def calls(monkeypatch):
    """把九個 Agent 都換成假的，只記下誰被叫到。"""
    seen = []

    def fake(key, admin, year):
        seen.append((key, admin.username, year))
        return f"假結果：{key}"
    monkeypatch.setattr(agent_dispatch, "RUNNERS", {key: fake for key in ALL})
    return seen


def login(app, username="adm"):
    client = app.test_client()
    client.post("/login", data={"username": username, "password": "pw"})
    return client


def wait():
    for thread in threading.enumerate():
        if thread.name.startswith("agent-dispatch-"):
            thread.join(20)


def year_of(client):
    html = client.get("/admin/agent/org").get_data(as_text=True)
    return int(html.split('<select name="year">', 1)[1].split('value="', 1)[1].split('"', 1)[0])


def states(app):
    with app.app_context():
        return {item["key"]: item["state"] for item in agent_dispatch.view(agent_dispatch.latest())["items"]}


def test_every_agent_has_a_runner_and_every_ai_helper_is_on_the_chart():
    assert set(agent_dispatch.RUNNERS) == set(ALL) and len(ALL) == len(CHANNELS) + 4


def test_chart_covers_ai_catalog(app):
    with app.app_context():
        team = agent_org.team()
    drawn = [key for head in team["heads"] for column in head["columns"] for key in column["keys"]]
    assert len(drawn) == len(set(drawn)) == team["count"]
    assert {item["key"] for item in ai_catalog.ITEMS} - set(agent_org.IN_FIELD) <= set(drawn)
    assert set(agent_org.SHORT_NAMES) == {item["key"] for item in ai_catalog.ITEMS} - set(agent_org.IN_FIELD)
    assert {key for key in drawn if team["people"][key]["dispatch"]} == set(ALL)


@pytest.mark.parametrize("keys", [["curriculum-agent"], ["day-two-year-agent", "form-source-agent"], ALL])
def test_one_some_or_all(app, calls, keys):
    client = login(app)
    year = year_of(client)
    response = client.post("/admin/agent/org/dispatch", data={"agents": keys, "year": year})
    assert response.status_code == 302 and "error" not in response.location
    wait()
    assert calls == [(key, "adm", year) for key in ALL if key in keys]
    assert states(app) == {key: "done" for key in keys}
    data = client.get("/admin/agent/org/status").get_json()
    assert data["running"] is False and data["finished"] == data["total"] == len(keys)
    with app.app_context():
        assert AuditLog.query.filter_by(action="agent.dispatch").one().detail_json["agents"] == [k for k in ALL if k in keys]


def test_one_failure_does_not_stop_the_rest(app, calls, monkeypatch):
    def broken(key, admin, year):
        raise RuntimeError("網站連不上")
    monkeypatch.setitem(agent_dispatch.RUNNERS, "curriculum-agent", broken)
    client = login(app)
    client.post("/admin/agent/org/dispatch", data={"agents": ["curriculum-agent", "form-source-agent"], "year": year_of(client)})
    wait()
    assert states(app) == {"curriculum-agent": "failed", "form-source-agent": "done"}
    assert "網站連不上" in client.get("/admin/agent/org").get_data(as_text=True)


def test_out_of_credit_skips_only_the_ai_ones(app, calls, monkeypatch):
    def broke(key, admin, year):
        raise agent_dispatch.OutOfCredit("額度用完")
    monkeypatch.setitem(agent_dispatch.RUNNERS, ALL[0], broke)
    client = login(app)
    client.post("/admin/agent/org/dispatch", data={"agents": ALL, "year": year_of(client)})
    wait()
    result = states(app)
    assert result[ALL[0]] == "failed"
    assert all(result[key] == ("skipped" if agent_dispatch.AGENTS[key]["ai"] else "done") for key in ALL[1:])


def test_stop_and_second_batch_is_refused(app, calls, monkeypatch):
    started, go = threading.Event(), threading.Event()

    def slow(key, admin, year):
        started.set()
        go.wait(20)
        return "做完了"
    monkeypatch.setitem(agent_dispatch.RUNNERS, "curriculum-agent", slow)
    client = login(app)
    year = year_of(client)
    try:
        client.post("/admin/agent/org/dispatch", data={"agents": ["curriculum-agent", "form-source-agent"], "year": year})
        assert started.wait(20)
        assert client.get("/admin/agent/org/status").get_json()["running"] is True
        again = client.post("/admin/agent/org/dispatch", data={"agents": ["form-source-agent"], "year": year})
        assert "error" in again.location
        client.post("/admin/agent/org/stop")
    finally:
        go.set()
        wait()
    assert states(app) == {"curriculum-agent": "done", "form-source-agent": "skipped"} and calls == []


def test_restart_marks_the_old_batch_as_interrupted(app):
    from datetime import datetime, timedelta, timezone
    with app.app_context():
        db.session.add(AgentTask(task_type=agent_dispatch.TASK_TYPE, requester_id=1, target_id=115, status="running",
                                 started_at=datetime.now(timezone.utc) - timedelta(minutes=1), result_json={"year": 115, "items": [
                                     {"key": "curriculum-agent", "state": "running", "note": ""},
                                     {"key": "form-source-agent", "state": "waiting", "note": ""}]}))
        db.session.commit()
        assert agent_dispatch.running() is None
    assert states(app) == {"curriculum-agent": "failed", "form-source-agent": "skipped"}


def test_bad_input_and_other_roles(app, calls):
    client = login(app)
    year = year_of(client)
    for data in ({"year": year}, {"agents": ["assistant_chat"], "year": year}, {"agents": ["curriculum-agent"], "year": 50}):
        assert "error" in client.post("/admin/agent/org/dispatch", data=data).location
    for username in ("sta", "113534903"):
        other = login(app, username)
        assert other.post("/admin/agent/org/dispatch", data={"agents": ALL, "year": year}).status_code in (302, 403)
        assert other.get("/admin/agent/org/status").status_code in (302, 403)
    wait()
    assert calls == []


def test_real_channel_runner_waits_for_the_background_thread(app, monkeypatch):
    """招生管道原本就自己在背景跑；派工要等它真的做完，才換下一個。"""
    from app.services import admission_channel_agents

    def fake_run(task, channel, year, school=None):
        time.sleep(0.5)
        task.result_json = {**task.result_json, "done": 3, "programs": 7, "added": 2}
        task.status = "succeeded"
        db.session.commit()
    monkeypatch.setattr(admission_channel_agents, "run", fake_run)
    with app.app_context():
        note = agent_dispatch._run_channel("day-two-year-agent", db.session.get(User, 1), 115)
    assert note == "查了 3 所學校，找到 7 個科系，新增 2 個候選"


@pytest.mark.parametrize("width", [375, 768, 1280])
def test_layout_fits_and_checkbox_is_usable(app, browser, width):  # noqa: F811
    client = login(app)
    with open_page(browser, client, "/admin/agent/org", width=width, height=800) as page:
        assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
        assert page.is_disabled("[data-org-send]")
        page.click("[data-org-all]")
        assert page.locator("[data-org-pick]:checked").count() == len(ALL)
        page.click("[data-org-none]")
        page.locator("[data-org-pick]").nth(2).check()
        assert "已勾 1 個" in page.inner_text("[data-org-count]") and not page.is_disabled("[data-org-send]")
