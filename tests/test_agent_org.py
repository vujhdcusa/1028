"""Agent 組織圖（/admin/agent/org）：內容從技能檔讀、連線照程式實際的呼叫、只有管理員能看。"""
import re
from pathlib import Path

import pytest

from app import create_app
from app.extensions import db
from app.models import User
from app.services import agent_org, agent_skills
from app.services.admission_channel_agents import CHANNELS
from tests.mobile_browser import browser, open_page  # noqa: F401（browser 是 fixture）

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture()
def app(tmp_path):
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True, "WTF_CSRF_ENABLED": False,
                      "TWO_FACTOR_REQUIRED": False, "ADMIN_TWO_FACTOR_REQUIRED": False,
                      "UPLOAD_FOLDER": str(tmp_path)})
    with app.app_context():
        db.create_all()
        for username, role in (("adm", "admin"), ("sta", "staff"), ("tea", "teacher"), ("113534903", "student")):
            user = User(username=username, display_name=f"合成{username}", role=role)
            user.set_password("pw")
            db.session.add(user)
        db.session.commit()
    return app


def login(client, username):
    return client.post("/login", data={"username": username, "password": "pw"})


def test_chart_covers_every_skill_file():
    chart = agent_org.chart()
    assert sorted([*chart["nodes"], agent_org.PATROL_SKILL, agent_org.JOINT_SKILL]) == agent_skills.slugs()
    assert [node["channel"] for node in chart["channels"]] == list(CHANNELS)


def test_definition_comes_from_skill_file():
    for slug in agent_skills.slugs():
        rows = agent_org.definition(slug)
        assert [name for name, _parts in rows] == ["負責什麼", "輸入", "用到的工具", "輸出", "什麼情況留空"], slug
        source = agent_skills.source(slug)
        for _name, parts in rows:
            for text, _is_code in parts:
                assert text in source


def test_code_names_are_marked():
    tools = dict(agent_org.definition("find-brochure"))["用到的工具"]
    assert ("search_web", True) in tools
    assert all("`" not in text for text, _is_code in tools)


def test_lines_match_real_calls():
    """圖上畫的線，程式裡要真的有那個呼叫；程式改了這裡會提醒要改圖。"""
    for slug, path in agent_org.CALLED_FROM.items():
        code = (ROOT / path).read_text(encoding="utf-8")
        assert f'agent_skills.instructions("{slug}"' in code, f"{path} 沒有讀 {slug}"
    channel_code = (ROOT / "app/services/admission_channel_agents.py").read_text(encoding="utf-8")
    assert 'agent_skills.instructions(CHANNELS[channel]["skill"])' in channel_code
    chart = agent_org.chart()
    for node in chart["channels"]:
        assert node["uses"] == ["find-brochure", "read-brochure-rules"]
    assert len(chart["nodes"]["find-brochure"]["used_by"]) == len(CHANNELS)
    assert chart["nodes"]["read-total-scoring"]["used_by"] == []
    assert (ROOT / "scripts/fill_scores_local.py").exists()


def test_waiting_counts_come_from_cards():
    cards = [{"key": "day", "waiting": 3, "forms_waiting": 2}, {"key": "night", "waiting": 4, "forms_waiting": 0}]
    chart = agent_org.chart(cards)
    assert chart["waiting"] == 7 and chart["forms_waiting"] == 2
    assert chart["nodes"]["day-two-year-agent"]["waiting"] == 3


def test_page_shows_every_agent(app):
    client = app.test_client()
    login(client, "adm")
    response = client.get("/admin/agent/org")
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    for slug in (agent_org.PATROL_SKILL, agent_org.JOINT_SKILL):
        assert f"/admin/upkeep/file/skill/{slug}" in html
    for slug in agent_org.chart()["nodes"]:
        assert f'data-org-node="{slug}"' in html and f'data-org-detail="{slug}"' in html
        assert f"/admin/agent/skills/{slug}" in html
    for config in CHANNELS.values():
        assert config["label"] in html
    assert "管理員核准後才生效" in html
    page = html.split("data-agent-org", 1)[1].split("<!-- agent-org end -->", 1)[0]
    assert "<details" not in page  # 使用者規定：不用摺疊一層包一層
    with app.app_context():
        people = agent_org.team()["people"]
    assert len(re.findall(r'data-org-detail="', html)) == len(people)


def test_page_is_admin_only(app):
    for username in ("sta", "tea", "113534903"):
        client = app.test_client()
        login(client, username)
        assert client.get("/admin/agent/org").status_code in (302, 403)


def test_sidebar_has_org_chart(app):
    client = app.test_client()
    login(client, "adm")
    html = client.get("/admin/agent/org").get_data(as_text=True)
    assert "Agent 組織圖" in html and 'href="/admin/agent/org"' in html


def test_shared_heading_matches_who_uses_them(app):
    """「讀總成績怎麼算」不是招生管道 Agent 用的，標題不能說三份都是它們在用。"""
    client = app.test_client()
    login(client, "adm")
    html = client.get("/admin/agent/org").get_data(as_text=True)
    assert "招生管道 Agent 會拿來用</h2>" not in html
    assert "前兩份招生管道 Agent 會用，第三份由本機指令使用" in html


def test_phone_popup_title_is_visible(app, browser):  # noqa: F811
    """手機點一張卡會跳出視窗，標題要看得到，不能被頂端列蓋住。"""
    client = app.test_client()
    login(client, "adm")
    with open_page(browser, client, "/admin/agent/org") as page:
        page.click('[data-org-node="find-brochure"]')
        covered = page.evaluate("""() => {
            const box = document.querySelector('dialog[open] h2').getBoundingClientRect();
            const top = document.elementFromPoint(box.left + 10, box.top + box.height / 2);
            return !top || !top.closest('dialog[open]') || box.top < 0;
        }""")
        assert not covered


def test_ai_off_notice_stays_on_page(app, browser):  # noqa: F811
    """AI 沒開時的提醒要留在畫面上，不能被共用程式收進標題旁的「?」。"""
    client = app.test_client()
    login(client, "adm")
    with open_page(browser, client, "/admin/agent/org") as page:
        assert "AI 現在沒有開啟" in page.inner_text("body")


# ---------- 2026-12-24～27：照「誰在用」分列，常用在左、不常用在右；最上面是最常做的事 ----------

def test_groups_cover_everyone_and_only_admin_row_can_be_dispatched(app):
    with app.app_context():
        team = agent_org.team()
    assert [group["label"] for group in team["groups"]] == ["學生", "導師", "科辦與科主任", "系統管理員"]
    placed = [key for group in team["groups"] for key in (*group["common"], *group["rare"])]
    assert set(placed) | set(team["shared_keys"]) == set(team["people"])    # 每個小助手都排得到
    for group in team["groups"]:
        assert group["common"], group["label"]      # 每種使用者至少有一個常用的
        assert not set(group["common"]) & set(group["rare"])
        for key in (*group["common"], *group["rare"]):
            assert team["people"][key]["dispatch"] == (group["code"] == "admin" and key != "security_check"), key
    assert set(team["dispatchable"]) <= set(placed)


def test_page_starts_with_what_to_do(app):
    client = app.test_client()
    login(client, "adm")
    html = client.get("/admin/agent/org").get_data(as_text=True)
    assert html.index("你最常做的事") < html.index("全部的 Agent（組織圖）")
    assert 'action="/admin/agent/org/one"' in html and "不會改掉你之前存的條件" in html
    assert html.count('class="org-who"') == 4 and html.count("org-who__part--rare") == 4
    assert "看給 AI 的指示原文" in html and "看技能檔原文" not in html


def test_demo_button_fills_the_form(app, browser):  # noqa: F811
    client = app.test_client()
    login(client, "adm")
    with open_page(browser, client, "/admin/agent/org") as page:
        page.click("[data-org-demo]")
        assert page.input_value('[data-org-one] [name="school"]') == "國立臺中科技大學"
        assert page.input_value('[data-org-one] [name="channel"]') == "day"
