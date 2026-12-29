"""作品集的新增表單（2026-12-01 使用者實測）：按「新增作品」要進作品表單，不能掉回活動表單。帳號是假資料，僅為測試資料。"""
import re

import pytest

from app import create_app
from app.extensions import db
from app.models import Portfolio, StudentProfile, User


@pytest.fixture
def client(tmp_path):
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True,
                      "WTF_CSRF_ENABLED": False, "UPLOAD_FOLDER": str(tmp_path)})
    with app.app_context():
        db.create_all()
        user = User(username="fake-works-stu", display_name="fake-works-stu", role="student")
        user.set_password("fake-test-password")
        db.session.add(user)
        db.session.commit()
        db.session.add(StudentProfile(user_id=user.id, student_no="113534990", class_name="資管科三甲", admission_year=113))
        db.session.commit()
        user_id = user.id
    client = app.test_client()
    client.application_ref = app
    with client.session_transaction() as session:
        session["user_id"] = user_id
    return client


def test_new_works_form_is_works_form_not_activity_form(client):
    html = client.get("/student/portfolio/new?category=works").get_data(as_text=True)
    assert "<title>新增作品｜" in html  # 導覽列另有「新增經歷」捷徑，所以只看頁面標題
    assert "作品名稱" in html and "活動名稱" not in html
    assert 'name="category" value="works"' in html
    assert "返回作品集" in html and "返回活動與經歷" not in html


def test_saving_works_keeps_works_category(client):
    client.post("/student/portfolio", data={"category": "works", "title": "校園導覽網站（測試）"})
    with client.application_ref.app_context():
        item = Portfolio.query.filter_by(title="校園導覽網站（測試）").one()
        assert item.category == "works"
        item_id = item.id
    html = client.get(f"/student/portfolio/{item_id}/edit").get_data(as_text=True)
    assert "編輯作品" in html and "作品網址" in html
    assert html.count('href="#evidence-title"') == 1  # 頁首的上傳按鈕只出現一次


def test_activity_form_lists_only_four_kinds_and_folds_picker(client):
    # 12-01 使用者：「為啥新增經歷裡面會有實習？」活動與經歷只列四類；已選好時收成一行
    html = client.get("/student/portfolio/new?category=service").get_data(as_text=True)
    cats = re.findall(r'name="category" data-label="[^"]*" value="(\w+)"', html)
    assert cats == ["activity", "competition", "service", "leadership"]
    assert "data-cat-pick>" in html and "類別：<b data-cat-current>服務學習</b>" in html
    assert "可直接修改" not in html


def test_works_page_has_one_add_button_and_no_school_links(client):
    html = client.get("/student/portfolio?category=works").get_data(as_text=True)
    assert html.count('href="/student/portfolio/new?category=works"') == 1
    assert "康寧資管科專題表格" not in html
    assert "康寧資管科專題表格" in client.get("/student/portfolio?category=project").get_data(as_text=True)


def test_project_form_unchanged(client):
    html = client.get("/student/portfolio/new?category=project").get_data(as_text=True)
    assert "新增專題作品" in html and 'name="category" value="project"' in html


def test_own_list_categories_use_their_own_title(tmp_path):
    """12-01 走查：從「新增實習」「新增學習檔案」進來，標題不再寫「新增經歷」。"""
    from tests.test_student_portfolio import login, portfolio_app
    app = portfolio_app(tmp_path)
    client = app.test_client(); login(client)
    # 合併時統一成左側選單的名稱（新增企業實習、新增課程學習成果）
    for category, title in (("internship", "新增企業實習"), ("coursework", "新增課程學習成果"), ("award", "新增獎狀")):
        page = client.get(f"/student/portfolio/new?category={category}").get_data(as_text=True)
        assert f"<title>{title}｜" in page, category
    assert "<title>新增經歷｜" in client.get("/student/portfolio/new?category=activity").get_data(as_text=True)


# ---- 12-01 排練：老師說「要先存草稿才能貼連結、才能用 AI」太多步；新增頁直接貼作品網址 ----

def test_new_works_form_has_link_field_and_analyze_button(client):
    html = client.get("/student/portfolio/new?category=works").get_data(as_text=True)
    assert 'name="external_url"' in html
    assert "作品連結在下一步" not in html
    assert 'name="analyze" value="1"' in html and "貼上網址，讓小助手填寫" in html
    # 活動表單不出現作品網址欄
    assert 'name="external_url"' not in client.get("/student/portfolio/new?category=service").get_data(as_text=True)


def test_new_works_with_link_saves_link_in_one_step(client):
    from app.models import PortfolioEvidence
    response = client.post("/student/portfolio", data={
        "category": "works", "title": "一步貼連結（測試）", "external_url": "https://github.com/example/fake-demo"})
    assert response.status_code == 302
    with client.application_ref.app_context():
        item = Portfolio.query.filter_by(title="一步貼連結（測試）").one()
        links = PortfolioEvidence.query.filter_by(portfolio_id=item.id).all()
        assert [link.external_url for link in links] == ["https://github.com/example/fake-demo"]
        assert links[0].evidence_type == "link"


def test_new_works_analyze_button_fills_fields_and_returns_to_edit(client, monkeypatch):
    """12-02 使用者「直接貼連結，由 AI 填寫表格，不要讓人填寫」：只貼網址，小助手直接填好欄位、回編輯頁等學生確認。僅為測試資料。"""
    from app.services import ai_gateway, project_link_reader
    monkeypatch.setattr(project_link_reader, "fetch", lambda url: "示範作品：校園導覽網站。")
    monkeypatch.setattr(ai_gateway, "order", lambda: ["gemini"])
    monkeypatch.setattr(ai_gateway, "generate_json", lambda *a, **k: ({
        "evidence": "示範作品", "summary": "用途：導覽", "uncertain": "",
        "title": "校園導覽網站", "description": "帶新生認識校園。", "role": "無法確認", "achievement": "", "domain_tags": "網頁"}, "fake"))
    response = client.post("/student/portfolio", data={
        "category": "works", "title": "", "external_url": "https://github.com/example/fake-demo", "analyze": "1"})
    with client.application_ref.app_context():
        item = Portfolio.query.one()
        assert item.status == "draft" and item.title == "校園導覽網站" and item.description == "帶新生認識校園。"
        assert not item.role  # 「無法確認」不寫進作品
        assert response.headers["Location"].endswith(f"/student/portfolio/{item.id}/edit")


def test_new_works_bad_link_or_analyze_without_link_saves_nothing(client):
    bad = client.post("/student/portfolio", data={
        "category": "works", "title": "壞網址（測試）", "external_url": "ftp://example.com/x"})
    assert "有效 http 或 https 網址" in bad.get_data(as_text=True)
    empty = client.post("/student/portfolio", data={"category": "works", "title": "沒貼網址（測試）", "analyze": "1"})
    assert "請先貼作品網址" in empty.get_data(as_text=True)
    with client.application_ref.app_context():
        assert Portfolio.query.count() == 0
