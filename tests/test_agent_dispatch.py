"""Agent 組織圖的派工：單選、多選、全選；一個一個查；壞掉、額度用完、停止都不能連累別人。全部用假 Agent，不連 AI、不上網。"""
import re
import threading
import time

import pytest

from app import create_app
from app.extensions import db
from app.models import AgentTask, AuditLog, User
from app.services import agent_dispatch, agent_org, agent_trial, ai_catalog, ai_gateway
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

    def fake(key, admin, year, value):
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
    return int(re.search(r'name="year" min="\d+" max="(\d+)"', html).group(1))  # 可以填的最晚一年，也要能派


def states(app):
    with app.app_context():
        return {item["key"]: item["state"] for item in agent_dispatch.view(agent_dispatch.latest())["items"]}


def test_every_agent_has_a_runner_and_every_ai_helper_is_on_the_chart():
    assert set(agent_dispatch.RUNNERS) == set(ALL) and len(ALL) == len(CHANNELS) + 5


def test_chart_covers_ai_catalog(app):
    with app.app_context():
        team = agent_org.team()
    drawn = [key for head in team["heads"] for column in head["columns"] for key in column["keys"]]
    assert len(drawn) == len(set(drawn)) == team["count"]
    assert {item["key"] for item in ai_catalog.ITEMS} - set(agent_org.IN_FIELD) <= set(drawn)
    assert set(agent_org.SHORT_NAMES) == {item["key"] for item in ai_catalog.ITEMS} - set(agent_org.IN_FIELD)
    assert {key for key in drawn if team["people"][key]["dispatch"]} == {*ALL, *agent_trial.TRIALS} == set(drawn)
    assert set(team["dispatchable"]) == set(ALL)        # 「全部重查」只重查官方網站，不跑試做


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
    def broken(key, admin, year, value):
        raise RuntimeError("網站連不上")
    monkeypatch.setitem(agent_dispatch.RUNNERS, "curriculum-agent", broken)
    client = login(app)
    client.post("/admin/agent/org/dispatch", data={"agents": ["curriculum-agent", "form-source-agent"], "year": year_of(client)})
    wait()
    assert states(app) == {"curriculum-agent": "failed", "form-source-agent": "done"}
    assert "網站連不上" in client.get("/admin/agent/org").get_data(as_text=True)


def test_out_of_credit_skips_only_the_ai_ones(app, calls, monkeypatch):
    def broke(key, admin, year, value):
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

    def slow(key, admin, year, value):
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
    for data in ({"year": year}, {"agents": ["nobody"], "year": year}, {"agents": ["curriculum-agent"], "year": 50}):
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
        note = agent_dispatch._run_channel("day-two-year-agent", db.session.get(User, 1), 115, {})
    assert note == "查了 3 所學校，找到 7 個科系，新增 2 個候選"


@pytest.mark.parametrize("width", [375, 768, 1280])
def test_layout_fits_and_checkbox_is_usable(app, browser, width):  # noqa: F811
    client = login(app)
    with open_page(browser, client, "/admin/agent/org", width=width, height=800) as page:
        assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
        assert page.is_disabled("[data-org-send]")
        page.click("[data-org-all]")
        assert page.locator("[data-org-pick]:checked").count() == page.locator("[data-org-pick]").count()
        assert f"已勾 {len(ALL) + len(agent_trial.TRIALS)} 個" in page.inner_text("[data-org-count]")      # 排在兩列的只算一次
        page.click("[data-org-none]")
        page.locator("[data-org-pick]").nth(2).check()
        assert "已勾 1 個" in page.inner_text("[data-org-count]") and not page.is_disabled("[data-org-send]")


def saved(app, key):
    with app.app_context():
        return agent_dispatch.condition(key)


def test_conditions_are_saved_and_used_by_the_next_batch(app, monkeypatch):
    got = {}

    def spy(key, admin, year, value):
        got[key] = (year, value)
        return "好"
    monkeypatch.setattr(agent_dispatch, "RUNNERS", {key: spy for key in ALL})
    client = login(app)
    newest = year_of(client)
    post = lambda key, **data: client.post(f"/admin/agent/org/{key}/condition", data=data)  # noqa: E731
    assert "message" in post("day-two-year-agent", year=newest - 2, schools="合成科技大學、合成商業大學, 合成科技大學").location
    post("required-forms-agent", channel="night")
    post("curriculum-agent", years=[111, 112])
    post("form-source-agent", sources=["im-project"])
    assert got == {}        # 只存條件，不會自己跑
    client.post("/admin/agent/org/dispatch", data={"agents": ALL, "year": newest - 1})
    wait()
    assert got["day-two-year-agent"] == (newest - 2, {"year": newest - 2, "schools": ["合成科技大學", "合成商業大學"]})
    assert got["required-forms-agent"] == (newest - 1, {"channel": "night"})
    assert got["curriculum-agent"][1] == {"years": [111, 112]} and got["form-source-agent"][1] == {"sources": ["im-project"]}
    assert got["skill-review-agent"] == (newest - 1, {})
    html = client.get("/admin/agent/org").get_data(as_text=True)
    assert html.count("有設條件") == 4 and "只查合成科技大學、合成商業大學" in html
    post("day-two-year-agent")      # 全部清空＝恢復全部都查
    assert saved(app, "day-two-year-agent") == {}


def test_save_and_run_one(app, calls):
    client = login(app)
    newest = year_of(client)
    client.post("/admin/agent/org/curriculum-agent/condition", data={"go": "run", "years": [112], "batch_year": newest})
    wait()
    assert calls == [("curriculum-agent", "adm", newest)] and saved(app, "curriculum-agent") == {"years": [112]}


def test_bad_conditions_are_refused(app):
    client = login(app)
    for key, data in (("day-two-year-agent", {"year": 50}), ("day-two-year-agent", {"schools": "、".join(f"合成{i}大學" for i in range(9))}),
                      ("required-forms-agent", {"channel": "nope"})):
        assert "error" in client.post(f"/admin/agent/org/{key}/condition", data=data).location
        assert saved(app, key) == {}
    assert client.post("/admin/agent/org/assistant_chat/condition", data={}).status_code == 404
    assert login(app, "sta").post("/admin/agent/org/curriculum-agent/condition", data={}).status_code in (302, 403)


def test_ticking_every_entry_year_means_all_so_new_years_are_included(app):
    client = login(app)
    client.post("/admin/agent/org/curriculum-agent/condition", data={"years": list(range(100, 200))})
    assert saved(app, "curriculum-agent") == {}


def test_one_missing_school_does_not_hide_the_others(app, monkeypatch):
    def fake(channel, admin, year, school):
        if school == "沒有這間":
            raise RuntimeError("官方名單裡沒有「沒有這間」")
        return {"done": 1, "programs": 2, "added": 1}
    monkeypatch.setattr(agent_dispatch, "_one_channel", fake)
    with app.app_context():
        note = agent_dispatch._run_channel("day-two-year-agent", db.session.get(User, 1), 115, {"schools": ["合成大學", "沒有這間"]})
    assert note.startswith("查了 1 所學校") and "沒有這間" in note


def test_clicking_a_person_opens_a_popup_without_scrolling(app, browser):  # noqa: F811
    client = login(app)
    with open_page(browser, client, "/admin/agent/org", width=375, height=800) as page:
        page.evaluate("document.querySelector('[data-org-node=\"curriculum-agent\"]').scrollIntoView({block: 'center'})")
        before = page.evaluate("scrollY")
        page.click('[data-org-node="curriculum-agent"]')
        assert page.locator("dialog[open]").count() == 1 and page.is_visible("#org-detail-curriculum-agent [data-org-run]")
        assert page.evaluate("scrollY") == before
        page.keyboard.press("Escape")
        assert page.locator("dialog[open]").count() == 0


# ---------- 2026-12-23：派工總結 ----------

def test_summary_counts_and_lists_what_needs_attention(app, monkeypatch):
    def broken(*_):
        raise RuntimeError("網站連不上")
    monkeypatch.setitem(agent_dispatch.RUNNERS, "curriculum-agent", broken)
    monkeypatch.setitem(agent_dispatch.RUNNERS, "form-source-agent", lambda *_: "假結果")     # 不真的連學校網站
    client = login(app)
    client.post("/admin/agent/org/dispatch", data={"agents": ["curriculum-agent", "form-source-agent"], "year": year_of(client)})
    wait()
    with app.app_context():
        summary = agent_dispatch.view(agent_dispatch.latest())["summary"]
    assert (summary["done"], summary["failed"], summary["skipped"]) == (1, 1, 0)
    assert "這一批派了 2 個" in summary["text"] and "沒查成 1 個" in summary["text"]
    assert [row["label"] for row in summary["attention"]] == ["修業科目表"] and "網站連不上" in summary["attention"][0]["note"]
    page = client.get("/admin/agent/org").get_data(as_text=True)
    assert "派工總結" in page and "要你看：<b>修業科目表</b>" in page
    assert client.get("/admin/agent/org/status").get_json()["summary"]["failed"] == 1


def test_no_summary_while_running(app):
    with app.app_context():
        from datetime import datetime, timezone
        task = AgentTask(task_type=agent_dispatch.TASK_TYPE, requester_id=1, target_id=115, status="running",
                         started_at=datetime.now(timezone.utc),
                         result_json={"year": 115, "items": [{"key": "curriculum-agent", "state": "running", "note": ""}]})
        assert agent_dispatch.view(task)["summary"] is None


# ---------- 2026-12-23：用量紀錄 ----------

def test_usage_is_recorded_per_agent_and_totalled(app, calls, monkeypatch):
    def uses_ai(key, *_):
        ai_gateway.record_use("admission_agent", "gemini", 1200, 2.4, True)
        ai_gateway.record_use("admission_agent", "ollama", 300, 1.0, False)
        return "查好了"
    monkeypatch.setitem(agent_dispatch.RUNNERS, ALL[0], uses_ai)
    client = login(app)
    client.post("/admin/agent/org/dispatch", data={"agents": [ALL[0], "curriculum-agent"], "year": year_of(client)})
    wait()
    with app.app_context():
        ai_gateway.record_use("student_agent", "gemini", 9999, 9, True)      # 別的功能用的不算進來
        view = agent_dispatch.view(agent_dispatch.latest())
    first, second = view["items"]
    assert first["usage"] == {"calls": 2, "failed": 1, "chars": 1500, "seconds": 3.4, "providers": {"gemini": 1, "ollama": 1}}
    assert "AI 呼叫 2 次" in first["usage_text"] and "其中 1 次沒成功" in first["usage_text"] and "1,500 字" in first["usage_text"]
    assert "usage" not in second and second["usage_text"] == ""             # 不用 AI 的不顯示用量
    assert "AI 呼叫 2 次" in view["summary"]["usage_text"]
    page = client.get("/admin/agent/org").get_data(as_text=True)
    assert "這一批的 AI 用量：AI 呼叫 2 次" in page


def test_gateway_counts_each_try_and_unlabelled_calls_follow_the_hint(app, monkeypatch):
    def down(_text, _schema):
        raise ai_gateway.AIUnavailable("連不上")
    with app.app_context():
        monkeypatch.setattr(ai_gateway, "order", lambda: ["gemini", "ollama"])
        monkeypatch.setattr(ai_gateway, "has_key", lambda _name: True)
        callers = {"gemini": down, "ollama": lambda _text, _schema: {"ok": True}}
        before = ai_gateway.usage(["agent_patrol"])
        with ai_gateway.counting_as("agent_patrol"):
            assert ai_gateway.generate_json("一二三四五", {}, callers=callers) == ({"ok": True}, "ollama")
        used = ai_gateway.usage_since(before, ["agent_patrol"])
    assert (used["calls"], used["failed"], used["chars"], used["providers"]) == (2, 1, 10, {"gemini": 1, "ollama": 1})


# ---------- 2026-12-27：查一所學校、一步一行的進度、查完直接去核對 ----------

def test_one_school_is_used_once_and_saved_condition_stays(app, monkeypatch):
    """「查這一所」只用這一次：之前存好的條件不能被改掉，下次派工還是照存的查。"""
    key, seen = CHANNELS["day"]["skill"], []
    monkeypatch.setattr(agent_dispatch, "RUNNERS", {name: (lambda k, admin, year, value: seen.append((k, value)) or "假結果") for name in ALL})
    client = login(app)
    with app.app_context():
        agent_dispatch.save_condition(key, {"schools": ["合成甲科技大學"]}, User.query.filter_by(username="adm").one())
        db.session.commit()
    response = client.post("/admin/agent/org/one", data={"school": " 合成乙科技大學 ", "channel": "day"})
    assert response.status_code == 302 and response.headers["Location"].endswith("#org-progress")
    wait()
    assert seen == [(key, {"schools": ["合成乙科技大學"]})]
    with app.app_context():
        assert agent_dispatch.condition(key) == {"schools": ["合成甲科技大學"]}
        item = agent_dispatch.view(agent_dispatch.latest())["items"][0]
        assert "只查合成乙科技大學" in item["what"]
    client.post("/admin/agent/org/dispatch", data={"agents": [key], "year": year_of(client)})
    wait()
    assert seen[-1] == (key, {"schools": ["合成甲科技大學"]})


@pytest.mark.parametrize("data", [{"school": "", "channel": "day"}, {"school": "合成甲大學、合成乙大學", "channel": "day"},
                                  {"school": "合" * 26, "channel": "day"}, {"school": "合成甲大學", "channel": "nope"}])
def test_one_school_refuses_bad_input(app, calls, data):
    client = login(app)
    response = client.post("/admin/agent/org/one", data=data)
    assert response.status_code == 302 and "error=" in response.headers["Location"]
    with app.app_context():
        assert AgentTask.query.count() == 0
    assert calls == []


def test_one_school_is_admin_only_and_needs_ai(app, calls, monkeypatch):
    assert login(app, "sta").post("/admin/agent/org/one", data={"school": "合成甲大學", "channel": "day"}).status_code in (302, 403)
    monkeypatch.setattr("app.routes.admin.ai_gateway_ready", lambda feature=None: False)
    response = login(app).post("/admin/agent/org/one", data={"school": "合成甲大學", "channel": "day"})
    assert "error=" in response.headers["Location"]
    wait()
    assert calls == []


def test_each_step_is_one_line_and_does_not_leak_to_the_next_agent(app, monkeypatch):
    """Agent 每做一步寫一行；查完留在紀錄裡，下一個 Agent 從空的開始。"""
    def fake(key, admin, year, value):
        agent_dispatch.say(f"{key} 第一步")
        agent_dispatch.say(f"{key} 第二步")
        return "假結果"
    monkeypatch.setattr(agent_dispatch, "RUNNERS", {name: fake for name in ALL})
    client = login(app)
    client.post("/admin/agent/org/dispatch", data={"agents": ALL[:2], "year": year_of(client)})
    wait()
    data = client.get("/admin/agent/org/status").get_json()
    for item in data["items"]:
        assert item["lines"] == [f"開始查「{item['label']}」", f"{item['key']} 第一步", f"{item['key']} 第二步"]
    html = client.get("/admin/agent/org").get_data(as_text=True)
    assert f"<li>{ALL[0]} 第二步</li>" in html and "data-progress-lines" in html
    assert agent_dispatch._live == []


def test_running_agent_shows_its_latest_lines(app, monkeypatch):
    gate, reached = threading.Event(), threading.Event()

    def slow(key, admin, year, value):
        agent_dispatch.say("做到一半")
        reached.set()
        gate.wait(10)
        return "假結果"
    monkeypatch.setattr(agent_dispatch, "RUNNERS", {name: slow for name in ALL})
    client = login(app)
    client.post("/admin/agent/org/dispatch", data={"agents": ALL[:1], "year": year_of(client)})
    assert reached.wait(10)
    data = client.get("/admin/agent/org/status").get_json()
    assert data["running"] and data["items"][0]["lines"][-1] == "做到一半" and data["summary"] is None
    gate.set()
    wait()


def test_finished_batch_offers_a_button_to_review(app, calls):
    client = login(app)
    key = CHANNELS["day"]["skill"]
    client.post("/admin/agent/org/dispatch", data={"agents": [key], "year": year_of(client)})
    wait()
    data = client.get("/admin/agent/org/status").get_json()
    assert data["summary"]["link"].startswith("/admin/agent") and "channel=day" in data["summary"]["link"]
    assert data["items"][0]["link"] == data["summary"]["link"]
    html = client.get("/admin/agent/org").get_data(as_text=True)
    assert "去核對查到的資料" in html and 'data-org-summary-go href="/admin/agent' in html


def test_channel_agent_reports_only_while_dispatched(app, monkeypatch):
    """派工時才把「說一行」掛到招生管道 Agent 上，查完就拿掉；沒掛的時候說了也不會出錯。"""
    from app.services import admission_channel_agents as channels
    during = []

    def fake_one(channel, admin, year, school):
        during.append(channels.REPORT.get(channel))
        channels._say(channel, f"{school}：假的一步")
        return {"done": 1, "programs": 2, "added": 1}
    monkeypatch.setattr(agent_dispatch, "_one_channel", fake_one)
    with app.app_context():
        admin = User.query.filter_by(username="adm").one()
        text = agent_dispatch._run_channel(CHANNELS["day"]["skill"], admin, 115, {"schools": ["合成甲科技大學"]})
    assert during == [agent_dispatch.say] and "合成甲科技大學：假的一步" in agent_dispatch._live
    assert "day" not in channels.REPORT and "查了 1 所學校" in text
    channels._say("day", "沒人聽也不會壞")
    del agent_dispatch._live[:]


def test_guide_tells_the_next_step_after_checking_one_school(app):
    """查一所學校的四步帶路：查到候選 → 第 3 步去核對那一所；整所核准 → 第 4 步；不是只查一所 → 第 1 步。"""
    from app.models import AdmissionProgram
    key = CHANNELS["day"]["skill"]
    shown = {"running": False, "year": 115, "items": [{"key": key, "condition": {"schools": ["合成科技大學"]}}]}
    with app.test_request_context():
        assert agent_dispatch.guide(None)["step"] == 1
        assert agent_dispatch.guide({**shown, "items": shown["items"] * 2})["step"] == 1
        assert agent_dispatch.guide({**shown, "running": True})["step"] == 2
        empty = agent_dispatch.guide(shown)
        assert (empty["step"], empty["empty"]) == (1, True)
        rows = [AdmissionProgram(program_code=f"G{n}", admission_year=115, school_name="合成科技大學", department_name=f"合成系{n}",
                                 admission_category="二技日間部申請入學", status="candidate") for n in range(3)]
        db.session.add_all(rows)
        db.session.commit()
        third = agent_dispatch.guide(shown)
        assert (third["step"], third["waiting"]) == (3, 3) and "q=" in third["link"] and "channel=day" in third["link"]
        for row in rows:
            row.status = "published"
        db.session.commit()
        done = agent_dispatch.guide(shown)
        assert (done["step"], done["ready"], done["waiting"]) == (4, 3, 0)


def test_admin_can_type_any_school_year_in_range(app, calls):
    """12-28 使用者：學年度要能自己填，不能只從清單選。"""
    client = login(app)
    newest = year_of(client)
    html = client.get("/admin/agent/org").get_data(as_text=True)
    assert 'select name="year"' not in html and f'可以填 {agent_dispatch.OLDEST_YEAR}～{newest}' in html
    client.post("/admin/agent/org/dispatch", data={"agents": ["form-source-agent"], "year": agent_dispatch.OLDEST_YEAR})
    wait()
    assert calls == [("form-source-agent", "adm", agent_dispatch.OLDEST_YEAR)]


@pytest.mark.parametrize("year", ["", "abc", "2026", "99", "-1", "115.5"])
def test_wrong_school_year_says_why_and_sends_nobody(app, calls, year):
    from urllib.parse import unquote_plus
    client = login(app)
    for path, data in (("dispatch", {"agents": ["form-source-agent"], "year": year}),
                       ("form-source-agent/condition", {"go": "run", "batch_year": year})):
        assert "學年度請填 100～" in unquote_plus(client.post(f"/admin/agent/org/{path}", data=data).location)
    wait()
    assert calls == []


# ---------- 2026-12-28 使用者：學生、導師、科辦三排也要能勾、能派（用假資料試做） ----------

TRIALS = list(agent_trial.TRIALS)


def rows_in_every_table():
    skip = {"agent_tasks", "audit_logs", "login_logs", "system_settings"}
    return {table.name: db.session.execute(db.select(db.func.count()).select_from(table)).scalar()
            for table in db.metadata.sorted_tables if table.name not in skip}


def answer(prompt, schema, documents=(), known=(), callers=None, feature=None):
    """假 AI：照要的欄位回一份固定答案。"""
    ai_gateway.record_use(feature or getattr(ai_gateway._hint, "feature", None), "ollama", len(prompt), 0.1, True)
    def fill(node):
        kind = node["type"].lower()
        if kind == "object":
            return {name: fill(child) for name, child in node.get("properties", {}).items() if name != "tool"}
        return [fill(node["items"])] if kind == "array" else 1 if kind == "integer" else "合成回答"
    return fill(schema), "ollama"


def test_every_helper_on_the_chart_can_be_tried():
    assert set(TRIALS) == {item["key"] for item in ai_catalog.ITEMS} - set(agent_org.IN_FIELD)
    assert not set(TRIALS) & set(ALL)


def test_all_other_rows_can_be_sent_and_leave_no_student_data(app, monkeypatch):
    from app.services import graduation_policy_summary, project_link_reader
    monkeypatch.setattr(ai_gateway, "generate_json", answer)
    monkeypatch.setattr(project_link_reader, "fetch", lambda url: "合成的公開專案說明，沒有個人資料。" * 5)
    monkeypatch.setattr(graduation_policy_summary, "refresh_if_due", lambda: {"summary": "合成摘要", "checked_on": "2026-12-28"})
    client = login(app)
    with app.app_context():
        before = rows_in_every_table()
    client.post("/admin/agent/org/dispatch", data={"agents": TRIALS, "year": year_of(client)})
    wait()
    with app.app_context():
        shown = agent_dispatch.view(agent_dispatch.latest())
        assert {item["key"]: (item["state"], item["note"]) for item in shown["items"] if item["state"] != "done"} == {}
        assert rows_in_every_table() == before
        assert len(shown["items"]) == len(TRIALS) and all(item["state_label"] == "試做成功" for item in shown["items"])
        assert "沒有存進任何學生的資料" in shown["summary"]["reminder"] and "候選" not in shown["summary"]["reminder"]
        used = {item["key"]: (item.get("usage") or {}).get("calls", 0) for item in shown["items"]}
        assert used["term_review"] == used["autobiography_draft"] == used["teacher_summary"] == 1 and used["security_check"] == 0


def test_trial_says_why_when_ai_does_not_answer(app, monkeypatch):
    def down(*_args, **_kwargs):
        raise ai_gateway.AIUnavailable("連不上")
    monkeypatch.setattr(ai_gateway, "generate_json", down)
    from app.services import project_link_reader
    monkeypatch.setattr(project_link_reader, "fetch", lambda url: "合成的公開專案說明，沒有個人資料。" * 5)
    ai_ones = [key for key in TRIALS if agent_trial.TRIALS[key]["ai"] and key != "graduation_policy"]
    client = login(app)
    client.post("/admin/agent/org/dispatch", data={"agents": ai_ones, "year": year_of(client)})
    wait()
    assert set(states(app).values()) == {"failed"}         # 退回固定規則也不能說成「試做成功」


def test_trial_respects_the_switch_in_ai_overview(app, monkeypatch):
    monkeypatch.setattr(ai_gateway, "ready", lambda feature=None: feature != "term_review")
    client = login(app)
    client.post("/admin/agent/org/dispatch", data={"agents": ["term_review", "staff_rules_search"], "year": year_of(client)})
    wait()
    assert states(app) == {"term_review": "skipped", "staff_rules_search": "done"}
    assert "AI 總覽" in client.get("/admin/agent/org").get_data(as_text=True)


def test_same_helper_in_two_rows_is_ticked_and_counted_once(app, browser):  # noqa: F811
    client = login(app)
    with open_page(browser, client, "/admin/agent/org", width=1280, height=900) as page:
        assert page.locator("[data-org-group]:visible").count() == 8       # 四排各有常用、不常用
        twins = page.locator('[data-org-pick][value="assistant_chat"]')
        assert twins.count() == 2
        twins.nth(0).check()
        assert twins.nth(1).is_checked() and "已勾 1 個" in page.inner_text("[data-org-count]")
        twins.nth(1).uncheck()
        assert not twins.nth(0).is_checked() and page.is_disabled("[data-org-send]")


def test_old_graduation_summary_is_not_called_a_success(app, monkeypatch):
    """讀不到學校文件時 refresh_if_due 會回舊摘要；試做要說沒做成。"""
    import json
    from datetime import datetime, timedelta, timezone

    from app.models import SystemSetting
    from app.services import form_source_agent, graduation_policy_summary

    def down(_url):
        raise OSError("連不上")
    monkeypatch.setattr(form_source_agent, "fetch", down)
    with app.app_context():
        db.session.add(SystemSetting(key=graduation_policy_summary.KEY, value=json.dumps({"digest": "x", "summary": "合成舊摘要"}),
                                     updated_at=datetime.now(timezone.utc) - timedelta(days=9)))
        db.session.commit()
        with pytest.raises(RuntimeError, match="舊摘要"):
            agent_trial.run("graduation_policy", lambda _text: None)
