"""W3：帳號管理搜尋與分頁、登入紀錄篩選與詳情、系統安全自我檢查（全部使用假資料，僅為測試資料）。"""
from app import create_app
from app.extensions import db
from app.models import AuditLog, StudentProfile, User


def make_app(**extra):
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True,
                      "WTF_CSRF_ENABLED": False, **extra})
    with app.app_context():
        db.create_all()
        admin = User(username="w3-admin", display_name="測試管理員", role="admin")
        admin.set_password("test-password")
        db.session.add(admin)
        for i in range(25):
            s = User(username=f"s{i:03d}", display_name=f"測試學生{i:02d}", role="student")
            s.set_password("test-password")
            db.session.add(s)
        for name, role in (("t1", "teacher"), ("f1", "staff")):
            u = User(username=name, display_name=f"測試{name}", role=role)
            u.set_password("test-password")
            db.session.add(u)
        db.session.commit()
        student = User.query.filter_by(username="s000").one()
        db.session.add_all([
            AuditLog(user_id=student.id, action="student.login", ip_address="10.0.0.5"),
            AuditLog(user_id=None, action="student.login_failed", ip_address="10.0.0.9",
                     detail_json={"username": "s999", "password": "SHOULD-NOT-SHOW"}),
            AuditLog(user_id=None, action="admin.login_failed", ip_address="10.0.0.9", detail_json={"username": "w3-admin"}),
            AuditLog(user_id=student.id, action="portfolio.confirm"),
        ])
        db.session.commit()
    return app


def admin_client(app):
    client = app.test_client()
    client.post("/login", data={"username": "w3-admin", "password": "test-password"})
    return client


# ---- 帳號管理 ----
def test_accounts_paginated_with_role_counts():
    client = admin_client(make_app())
    html = client.get("/admin/accounts").get_data(as_text=True)
    assert "測試學生00" in html and "測試學生24" not in html  # 每頁 20 筆
    assert "學生 <b>25</b>" in html and "導師 <b>1</b>" in html and "管理員 <b>1</b>" in html
    page2 = client.get("/admin/accounts?role=student&page=2").get_data(as_text=True)
    assert "測試學生24" in page2 and "測試學生00" not in page2


def test_accounts_search_by_name_username_and_role():
    client = admin_client(make_app())
    assert "測試學生07" in client.get("/admin/accounts?q=學生07").get_data(as_text=True)
    html = client.get("/admin/accounts?q=s012").get_data(as_text=True)
    assert "測試學生12" in html and "測試學生13" not in html
    html = client.get("/admin/accounts?role=teacher").get_data(as_text=True)
    assert "測試t1" in html and "測試學生00" not in html
    assert "沒有符合" in client.get("/admin/accounts?q=不存在的人").get_data(as_text=True)


def test_accounts_bad_page_and_role_do_not_crash():
    client = admin_client(make_app())
    assert client.get("/admin/accounts?page=abc&role=hack").status_code == 200
    assert client.get("/admin/accounts?page=999").status_code == 200


# ---- 登入紀錄 ----
def test_login_logs_filter_success_failed():
    client = admin_client(make_app())
    allhtml = client.get("/admin/login-logs").get_data(as_text=True)
    assert "學生登入密碼錯誤" in allhtml and "portfolio.confirm" not in allhtml
    ok = client.get("/admin/login-logs?result=success").get_data(as_text=True)
    assert "10.0.0.5" in ok and "10.0.0.9" not in ok
    bad = client.get("/admin/login-logs?result=failed").get_data(as_text=True)
    assert "10.0.0.9" in bad and "10.0.0.5" not in bad
    assert "s999" in client.get("/admin/login-logs?result=failed&q=s999").get_data(as_text=True)


def test_login_log_detail_hides_unlisted_fields():
    app = make_app()
    client = admin_client(app)
    with app.app_context():
        row = AuditLog.query.filter_by(action="student.login_failed").one()
        rid = row.id
        other = AuditLog.query.filter_by(action="portfolio.confirm").one().id
    html = client.get(f"/admin/login-logs/{rid}").get_data(as_text=True)
    assert "10.0.0.9" in html and "s999" in html and "SHOULD-NOT-SHOW" not in html
    assert client.get(f"/admin/login-logs/{other}").status_code == 404
    assert client.get("/admin/login-logs/99999").status_code == 404


def test_new_admin_pages_require_admin():
    app = make_app()
    client = app.test_client()
    client.post("/login", data={"username": "s000", "password": "test-password"})
    for path in ("/admin/login-logs", "/admin/login-logs/1", "/admin/security-check"):
        assert client.get(path).status_code in (302, 401, 403)


# ---- 安全自我檢查 ----
def test_security_check_shows_status_not_secrets():
    app = make_app(SECRET_KEY="dev-secret-key", AI_ENABLED=True, AI_PROVIDER="gemini",
                   AI_API_KEY="REAL-LOOKING-KEY-12345", TWO_FACTOR_KEY="ANOTHER-SECRET-VALUE",
                   MAIL_SMTP_PASSWORD="smtp-pass-xyz")
    html = admin_client(app).get("/admin/security-check").get_data(as_text=True)
    assert "金鑰" in html and "範例" in html
    for secret in ("dev-secret-key", "REAL-LOOKING-KEY-12345", "ANOTHER-SECRET-VALUE", "smtp-pass-xyz"):
        assert secret not in html


def test_security_page_shows_protections_and_last_audit():
    """2026-11-26 使用者：資安檢查頁除了設定檢查，也要列出已有的資安防護與最近一次資安測試。"""
    from app.services import security_check
    app = make_app()
    client = admin_client(app)
    html = client.get("/admin/security-check").get_data(as_text=True)
    assert "<h1>資安檢查</h1>" in html
    for marker in ("data-security-settings", "data-security-protections", "data-security-audit"):
        assert marker in html
    for label, _, _ in security_check.PROTECTIONS:
        assert label in html
    assert "高風險 4 項" in html and "已修正" in html and "待確認" in html
    with app.test_request_context():
        from flask import url_for
        links = [url_for(endpoint) for _, _, endpoint in security_check.PROTECTIONS if endpoint]
    for link in links:  # 每個「去看」連結都要能打開
        assert client.get(link).status_code == 200, link


def test_security_check_service_flags():
    from app.services import security_check
    app = make_app(SECRET_KEY="a-long-random-production-style-key-0123456789abcdef", LOCAL_DEMO_MODE=True,
                   DEMO_ACCOUNTS=[("x", "y")])
    with app.app_context():
        items = {i["key"]: i for i in security_check.run()}
    assert items["secret_key"]["status"] == "ok"
    assert items["demo_mode"]["status"] == "bad"
    assert items["demo_quick_login"]["status"] == "bad"
    app2 = make_app(SECRET_KEY="local-demo-only-not-for-production")
    with app2.app_context():
        assert {i["key"]: i for i in security_check.run()}["secret_key"]["status"] == "bad"


def test_admin_nav_lists_new_pages():
    app = make_app()
    with app.test_request_context():
        from app.services.staff_nav import staff_nav_groups
        admin = User.query.filter_by(username="w3-admin").one()
        urls = [url for _, _, items in staff_nav_groups(admin) for _, url, _ in items]
    assert "/admin/login-logs" in urls and "/admin/security-check" in urls
