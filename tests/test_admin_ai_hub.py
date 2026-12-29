"""管理員「AI 與 Agent」分類與各頁（G 批）。僅為測試資料（合成）。"""
import re

import pytest

from app import create_app
from app.extensions import db
from app.models import StudentProfile, User


@pytest.fixture()
def app(tmp_path):
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True, "WTF_CSRF_ENABLED": False,
                      "TWO_FACTOR_REQUIRED": False, "ADMIN_TWO_FACTOR_REQUIRED": False,
                      "UPLOAD_FOLDER": str(tmp_path)})
    with app.app_context():
        db.create_all()
        for username, role, title in (("adm", "admin", None), ("chief", "staff", "主任"), ("tea", "teacher", None),
                                      ("113534903", "student", None)):
            user = User(username=username, display_name=f"合成{username}", role=role, job_title=title)
            user.set_password("pw")
            db.session.add(user)
        db.session.flush()
        stu = User.query.filter_by(username="113534903").one()
        db.session.add(StudentProfile(user_id=stu.id, student_no="113534903", class_name="資管科三甲", admission_year=113))
        db.session.commit()
    return app


def login(app, username):
    client = app.test_client()
    client.post("/login", data={"username": username, "password": "pw"})
    return client


def sidebar_groups(html):
    side = html.split('<aside class="sidebar"', 1)[1].split("</aside>", 1)[0]
    groups = []
    for block in side.split('<section class="sidebar__group"')[1:]:
        name = re.search(r'data-sidebar-group="(.*?)"', block).group(1)
        labels = [re.sub(r"<[^>]+>", "", m).strip() for m in re.findall(r'<a class="sidebar__link[^"]*"[^>]*>(.*?)</a>', block, re.S)]
        groups.append((name, labels))
    return groups


# ---------- G1：側欄 ----------

def test_admin_sidebar_has_ai_group_second_in_order(app):
    html = login(app, "adm").get("/admin/dashboard").get_data(as_text=True)
    side = html.split('<aside class="sidebar"', 1)[1].split("</aside>", 1)[0]
    titles = re.findall(r'<span class="sidebar__group-name">(.*?)</span>', side, re.S)
    assert titles[0] == "AI 與 Agent"  # 「開始」只有一項，直接顯示成連結；AI 與 Agent 是第一個大類，緊接在它後面
    assert side.index("系統總覽") < side.index("AI 與 Agent") < side.index("帳號與角色")
    ai = dict(sidebar_groups(html))["AI 與 Agent"]
    # 11-30 加「資管科最新活動 Agent」（排程抓官網最新活動）
    # 12-23 加「Agent 照什麼規則做」（唯讀的規則公開頁）
    assert ai == ["AI 總覽", "AI 設定", "AI 模型設定", "小助手", "升學管道與簡章 Agent", "Agent 組織圖", "Agent 照什麼規則做",
                  "資管科最新活動 Agent", "AI 執行紀錄與額度"]


def test_ai_items_not_duplicated_in_other_groups(app):
    groups = sidebar_groups(login(app, "adm").get("/admin/dashboard").get_data(as_text=True))
    for name, labels in groups:
        if name == "AI 與 Agent":
            continue
        for label in ("AI 設定", "升學管道與簡章 Agent", "AI 執行紀錄與額度"):
            assert label not in labels, f"{label} 還留在「{name}」"
    flat = [label for _name, labels in groups for label in labels]
    assert len(flat) == len(set(flat))


# ---------- G2：AI 總覽 ----------

def test_ai_overview_only_admin(app):
    assert login(app, "adm").get("/admin/ai-overview").status_code == 200
    assert login(app, "113534903").get("/admin/ai-overview").status_code == 403
    assert login(app, "chief").get("/admin/ai-overview").status_code == 403
    assert login(app, "tea").get("/admin/ai-overview").status_code == 403
    assert app.test_client().get("/admin/ai-overview").status_code in (401, 302)


def test_ai_overview_shows_status_and_groups(app):
    html = login(app, "adm").get("/admin/ai-overview").get_data(as_text=True)
    assert "data-ai-masking" in html and "送出前一律遮蔽個資" in html
    for label in ("學生在用", "導師在用", "科辦與主任在用", "管理員在用", "系統自動"):
        assert label in html
    for name in ("幫學生擬自傳草稿", "自傳小助手", "右下角小助手聊天", "把實習與學習檔案整理成摘要", "專題作品分析",
                 "獎懲紀錄分類", "學期檢視草稿", "畢業規定摘要", "導師班級資料 AI 摘要", "實習履歷自傳",
                 "升學簡章 Agent", "Agent 巡檢", "資安檢查"):
        assert name in html, name
    assert "沒有紀錄" in html
    assert "OCR" not in html.split("<main", 1)[-1].replace("圖片先在本機辨識成文字", "")  # OCR 不是 AI，不出現在總覽
    assert "不會把圖片送給 AI" in html


def test_every_overview_link_opens(app):
    client = login(app, "adm")
    html = client.get("/admin/ai-overview").get_data(as_text=True)
    links = set(re.findall(r'href="(/admin[^"#]*)"', html))
    assert len(links) >= 5
    for link in links:
        assert client.get(link).status_code == 200, link


# ---------- G5：小助手 ----------

def test_assistant_page_lists_registered_tools_and_explains(app):
    from app.services import assistant_tools
    html = login(app, "adm").get("/admin/ai-assistant").get_data(as_text=True)
    registries = list(assistant_tools.STUDENT_TOOLS.values()) + list(assistant_tools.TEACHER_TOOLS.values())
    for name in assistant_tools.STUDENT_TOOLS.keys() | assistant_tools.TEACHER_TOOLS.keys():
        assert f'data-tool="{name}"' in html, name
    for _fn, declaration, _label in registries:
        assert declaration["description"] in html
    assert "規劃待辦" in html and "按「同意」才建立" in html
    assert "offline_answer" in html and "沒開 AI" in html
    assert "科辦與主任" in html and "管理員" in html


def test_every_registered_tool_has_reads_and_example():
    from app.services import ai_assistant_catalog
    for row in ai_assistant_catalog.tools():
        assert row["reads"] and row["example"], f"{row['name']} 缺「會讀哪些資料」或「範例問法」"
        assert row["roles"]


def test_tool_roles_follow_registries():
    from app.services import ai_assistant_catalog
    by_name = {row["name"]: row["roles"] for row in ai_assistant_catalog.tools()}
    assert by_name["search_department_rules"] == ["學生", "導師"]
    assert by_name["get_my_overview"] == ["學生"] and by_name["list_my_class_students"] == ["導師"]


def test_assistant_page_only_admin(app):
    assert login(app, "adm").get("/admin/ai-assistant").status_code == 200
    for username in ("113534903", "chief", "tea"):
        assert login(app, username).get("/admin/ai-assistant").status_code == 403


def test_ocr_stays_in_system_settings_not_ai_group(app):
    groups = dict(sidebar_groups(login(app, "adm").get("/admin/dashboard").get_data(as_text=True)))
    assert "OCR 辨識設定" in groups["系統設定"]
    assert "OCR 辨識設定" not in groups["AI 與 Agent"]


# ---------- G7：AI 執行紀錄與額度 ----------

def test_ai_runs_page_renamed_with_two_parts_and_quota_howto(app):
    client = login(app, "adm")
    html = client.get("/admin/ai-runs").get_data(as_text=True)
    assert "<h1>AI 執行紀錄與額度</h1>" in html
    assert 'id="runs-part"' in html and 'id="quota-part"' in html
    assert html.index('id="runs-part"') < html.index('id="quota-part"')
    assert "SCHOOL_AI_DAILY_LIMIT" in html and "data-quota-howto" in html
    assert "data-quota" in html  # 原本的額度區塊還在
    side = html.split('<aside class="sidebar"', 1)[1].split("</aside>", 1)[0]
    assert "AI 執行紀錄與額度" in side and ">AI 執行紀錄<" not in side
    assert 'aria-current="page"' in side
    assert client.get("/admin/ai-runs?range=7").status_code == 200  # 舊網址與篩選照常


def test_ai_runs_still_only_admin(app):
    for username in ("113534903", "chief", "tea"):
        assert login(app, username).get("/admin/ai-runs").status_code == 403


# ---------- G8：AI 模型設定 ----------

def test_models_page_shows_models_notes_and_ollama_list(app, monkeypatch):
    from app.services import ai_models
    monkeypatch.setattr(ai_models, "installed_ollama", lambda timeout=3: (["qwen2.5:14b", "mystery:1b"], None))
    html = login(app, "adm").get("/admin/ai-models").get_data(as_text=True)
    for name in ("gemini", "openai", "anthropic", "ollama", "chatgpt"):
        assert f'data-provider="{name}"' in html
    assert "gemini-2.5-flash" in html and "自傳和其他功能一樣" in html  # 12-17：沒設自傳專用模型就照實寫
    assert "qwen2.5:14b" in html and "mystery:1b" in html and "還沒有用途說明" in html
    assert "適合做什麼" in html


def test_models_page_survives_ollama_down(app, monkeypatch):
    from app.services import ai_models
    monkeypatch.setattr(ai_models, "installed_ollama", lambda timeout=3: ([], "連不上本機 Ollama（可能沒開），所以看不到已下載的模型。"))
    html = login(app, "adm").get("/admin/ai-models").get_data(as_text=True)
    assert "連不上本機 Ollama" in html


def test_installed_ollama_never_raises(app):
    from app.services import ai_models
    with app.app_context():
        app.config["OLLAMA_URL"] = "http://127.0.0.1:1"  # 沒有服務
        names, error = ai_models.installed_ollama(timeout=1)
    assert names == [] and error


def test_models_save_writes_one_setting_and_audit(app, monkeypatch):
    from app.models import AuditLog
    from app.services import ai_gateway, ai_models
    monkeypatch.setattr(ai_models, "installed_ollama", lambda timeout=3: ([], None))
    client = login(app, "adm")
    html = client.post("/admin/ai-models", data={"model_gemini": "gemini-test-1"}).get_data(as_text=True)
    assert "已儲存" in html
    with app.app_context():
        assert ai_gateway.model("gemini") == "gemini-test-1"
        log = AuditLog.query.filter_by(action="ai.model").one()
        assert log.detail_json["changes"]["gemini"]["to"] == "gemini-test-1"
    # 沒變就不再寫紀錄
    client.post("/admin/ai-models", data={"model_gemini": "gemini-test-1"})
    with app.app_context():
        assert AuditLog.query.filter_by(action="ai.model").count() == 1


def test_ai_settings_page_points_to_models_page_and_shares_setting(app):
    from app.services import ai_gateway
    client = login(app, "adm")
    html = client.get("/admin/ai").get_data(as_text=True)
    assert "/admin/ai-models" in html and 'name="model_gemini"' not in html  # 不做兩份會打架的輸入
    client.post("/admin/ai-models", data={"model_openai": "gpt-shared"})
    with app.app_context():
        assert ai_gateway.model("openai") == "gpt-shared"
    assert "gpt-shared" in client.get("/admin/ai").get_data(as_text=True)


def test_models_page_only_admin(app):
    assert login(app, "adm").get("/admin/ai-models").status_code == 200
    for username in ("113534903", "chief", "tea"):
        client = login(app, username)
        assert client.get("/admin/ai-models").status_code == 403
        assert client.post("/admin/ai-models", data={"model_gemini": "x"}).status_code == 403


# ---------- G6：積木版面 ----------

def test_overview_is_bricks_with_four_header_bricks_and_link_per_item(app):
    from app.services import ai_catalog
    html = login(app, "adm").get("/admin/ai-overview").get_data(as_text=True)
    assert "css/admin-ai-overview.css" in html
    for brick in ("ai-on", "models", "usage", "masking"):
        assert f'data-brick="{brick}"' in html
    assert "近 30 天用量與額度" in html
    assert html.count("data-ai-item=") == len(ai_catalog.ITEMS)
    for item in ai_catalog.ITEMS:  # 每一塊都能點進設定頁或說明
        block = html.split(f'data-ai-item="{item["key"]}"', 1)[1].split("</li>", 1)[0]
        assert 'class="brick__go"' in block and 'href="/admin/' in block


def test_brick_css_is_grid_one_two_four_columns():
    from pathlib import Path
    css = (Path(__file__).resolve().parents[1] / "app/static/css/admin-ai-overview.css").read_text(encoding="utf-8")
    assert "display: grid" in css
    assert "grid-template-columns: 1fr" in css          # 手機一欄
    assert "min-width: 700px" in css and "repeat(2, 1fr)" in css   # 平板兩欄
    assert "min-width: 1100px" in css and "repeat(4, 1fr)" in css  # 電腦四欄
    assert "span 2" in css                               # 大小不一


def test_model_name_refuses_chinese_and_spaces(app):
    """12-02 使用者：「這個怎麼可以打中文」。AI 模型名稱打中文原本照存，之後呼叫 AI 全部失敗。
    前端只收英數與 . _ : / -，伺服器再擋一次並用中文說明。僅為測試資料。"""
    from app.services import ai_gateway
    admin = login(app, "adm")
    page = admin.get("/admin/ai-models").get_data(as_text=True)
    assert 'name="model_gemini"' in page and r'pattern="[A-Za-z0-9._:\/\-]+"' in page
    res = admin.post("/admin/ai-models", data={"model_gemini": "雙子 模型"})
    assert res.status_code == 400 and "模型名稱只能" in res.get_data(as_text=True)
    with app.app_context():
        assert ai_gateway.model("gemini") != "雙子 模型"
    ok = admin.post("/admin/ai-models", data={"model_gemini": "gemini-2.5-pro"})
    assert ok.status_code == 200
