"""顯示程式位置（2026-11-29）：只有系統管理員看得到；其他角色 HTML 完全不輸出。僅為測試資料。"""
import os

import pytest

from app import create_app
from app.extensions import db
from app.models import User


@pytest.fixture
def app():
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True, "WTF_CSRF_ENABLED": False})
    with app.app_context():
        db.create_all()
        for name, role in [("loc-admin", "admin"), ("loc-t1", "teacher"), ("loc-f1", "staff"), ("loc-stu", "student")]:
            user = User(username=name, display_name=f"測試{name}", role=role)
            user.set_password("pw-Test-1234")
            db.session.add(user)
        db.session.commit()
    return app


def login(app, username):
    client = app.test_client()
    client.post("/login", data={"username": username, "password": "pw-Test-1234"})
    return client


def test_admin_sees_template_view_and_css_with_full_paths(app):
    html = login(app, "loc-admin").get("/admin/accounts").get_data(as_text=True)
    assert 'data-code-loc' in html and "js/code-locator.js" in html
    assert 'aria-label="程式位置（只有管理員看得到）"' in html  # 11-30 W11：收起時只是小圓點，要有無障礙名稱
    root = os.path.dirname(app.root_path)
    assert "app/routes/admin.py" in html and "accounts()" in html  # 路由函式：檔案、函式名、行號
    assert "app/templates/admin_accounts.html" in html or "app/templates/admin/" in html  # 畫面模板
    assert os.path.normpath(os.path.join(root, "app/templates/base.html")) in html  # 點一下複製的是完整路徑
    assert "樣式檔" in html or "共用" in html


@pytest.mark.parametrize("username,path", [("loc-t1", "/teacher/dashboard"), ("loc-f1", "/staff/dashboard"), ("loc-stu", "/student/dashboard")])
def test_other_roles_get_no_locator_html(app, username, path):
    client = login(app, username)
    response = client.get(path, follow_redirects=True)
    html = response.get_data(as_text=True)
    assert response.status_code == 200
    assert "data-code-loc" not in html and "code-locator" not in html and "這一頁的程式位置" not in html


def test_logged_out_pages_have_no_locator(app):
    client = app.test_client()
    for path in ("/", "/login", "/admin/login"):
        assert "data-code-loc" not in client.get(path).get_data(as_text=True)


def test_every_admin_get_page_renders_with_locator(app):
    """管理員能進的頁面（不帶參數的 GET 網址）都能正常顯示，而且都有程式位置。"""
    client = login(app, "loc-admin")
    checked = 0
    for rule in app.url_map.iter_rules():
        if "GET" not in rule.methods or rule.arguments or not rule.rule.startswith("/admin"):
            continue
        if any(word in rule.rule for word in ("logout", "export", "download", "backup", ".csv", ".xlsx", ".docx", "/api/")):
            continue
        response = client.get(rule.rule)
        if response.status_code != 200 or "text/html" not in response.content_type:
            continue
        html = response.get_data(as_text=True)
        if "<html" not in html:
            continue
        assert "data-code-loc" in html, rule.rule
        checked += 1
    assert checked > 10
