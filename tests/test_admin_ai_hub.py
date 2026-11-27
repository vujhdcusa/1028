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
    assert ai == ["AI 總覽", "AI 設定", "升學管道與簡章 Agent", "OCR 辨識設定", "AI 執行紀錄"]


def test_ai_items_not_duplicated_in_other_groups(app):
    groups = sidebar_groups(login(app, "adm").get("/admin/dashboard").get_data(as_text=True))
    for name, labels in groups:
        if name == "AI 與 Agent":
            continue
        for label in ("AI 設定", "升學管道與簡章 Agent", "OCR 辨識設定", "AI 執行紀錄"):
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
    assert "data-ai-masking" in html and "遮蔽姓名、學號" in html
    for label in ("學生在用", "導師在用", "科辦與主任在用", "管理員在用", "系統自動"):
        assert label in html
    for name in ("幫學生擬自傳草稿", "自傳小助手", "右下角小助手聊天", "把實習與學習檔案整理成摘要", "專題作品分析",
                 "獎懲紀錄分類", "學期檢視草稿", "畢業規定摘要", "導師班級資料 AI 摘要", "實習履歷自傳",
                 "升學簡章 Agent", "Agent 巡檢", "文字辨識（OCR）", "資安檢查"):
        assert name in html, name
    assert "沒有紀錄" in html


def test_every_overview_link_opens(app):
    client = login(app, "adm")
    html = client.get("/admin/ai-overview").get_data(as_text=True)
    links = set(re.findall(r'href="(/admin[^"#]*)"', html))
    assert len(links) >= 5
    for link in links:
        assert client.get(link).status_code == 200, link
