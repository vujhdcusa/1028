"""功能開關（2026-11-25 使用者決定）：電子獎狀、雙重驗證（六位數驗證碼）預設隱藏，系統管理員在「功能開關」頁切換。

隱藏時：入口消失、直接打網址顯示「此功能目前未開放」不出錯、其他功能照常、資料保留。開啟時一切恢復。
另含走查 P1-16：工作台不再說「電子獎狀功能目前關閉」，開啟時待處理件數算進電子獎狀。
全部是合成帳號，僅為測試資料。
"""
import pyotp
import pytest

from app import create_app
from app.extensions import db
from app.models import AuditLog, AwardCertificate, Portfolio, StudentProfile, SystemSetting, User
from app.services import feature_switches, two_factor


@pytest.fixture()
def app(tmp_path):
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True,
                      "WTF_CSRF_ENABLED": False, "UPLOAD_FOLDER": str(tmp_path)})
    with app.app_context():
        db.create_all()
        users = {}
        for username, role, title in (("adm", "admin", None), ("chief", "staff", "主任"), ("assistant", "staff", "科助"),
                                      ("stu", "student", None)):
            user = User(username=username, display_name=f"合成{username}", role=role, job_title=title)
            user.set_password("pw")
            db.session.add(user)
            users[username] = user
        db.session.flush()
        # 11-30 起電子獎狀程式預設開啟；這裡的測試都從「已存成關閉」開始（預設開啟另見 test_ta_certificate_school_format.py）
        db.session.add(SystemSetting(key=feature_switches.SWITCHES["e_certificate"]["key"], value="0"))
        db.session.add(StudentProfile(user_id=users["stu"].id, student_no="111534990", class_name="資管科三甲",
                                      admission_year=111))
        record = Portfolio(student_id=users["stu"].id, title="1141學期協助資管科社團活動共1次（僅為測試資料）",
                           category="service", school_year=114, semester=1, source="award_record")
        db.session.add(record)
        db.session.add(AwardCertificate(portfolio=record, status="pending", title="服務證明", issuer="資管科",
                                        body="僅為測試資料"))
        db.session.commit()
    return app


def login(app, username):
    client = app.test_client()
    client.post("/login", data={"username": username, "password": "pw"})
    return client


def switch(app, name, enabled):
    client = login(app, "adm")
    response = client.post("/admin/feature-switches", data={"feature": name, "enabled": "1" if enabled else "0"})
    assert response.status_code == 302
    with app.app_context():
        assert feature_switches.is_enabled(name) is enabled


def page(client, path):
    response = client.get(path)
    assert response.status_code == 200, path
    return response.get_data(as_text=True)


# ---- 管理員頁 ----

def test_both_switches_are_hidden_when_saved_off_and_listed_on_admin_page(app):
    with app.app_context():
        assert feature_switches.is_enabled("e_certificate") is False
        assert feature_switches.is_enabled("two_factor") is False
    client = login(app, "adm")
    html = page(client, "/admin/feature-switches")
    # 11-28：效果開關反過來顯示（開啟＝有動畫），預設關閉的是獎狀、雙重驗證與新版版面（11-28 新增）
    assert html.count('role="switch" aria-checked="false"') == 4  # 12-02 加「學生可用自己的 Gemini 金鑰寫自傳」，預設也是關
    assert "新版版面：目前關閉，按一下開啟" in html
    assert "電子獎狀：目前關閉，按一下開啟" in html and "雙重驗證（六位數驗證碼）：目前關閉，按一下開啟" in html
    assert 'href="/admin/feature-switches"' in page(client, "/admin/dashboard")  # 側欄「系統設定」看得到


def test_switching_back_and_forth_is_logged(app):
    switch(app, "two_factor", True)
    switch(app, "two_factor", False)
    switch(app, "e_certificate", True)
    with app.app_context():
        two = [log.detail_json for log in AuditLog.query.filter_by(action="system.two_factor_switch")]
        cert = [log.detail_json for log in AuditLog.query.filter_by(action="system.e_certificate_switch")]
    assert two == [{"from": False, "to": True}, {"from": True, "to": False}]
    assert cert == [{"from": False, "to": True}]


def test_only_admin_can_switch(app):
    response = login(app, "chief").post("/admin/feature-switches", data={"feature": "two_factor", "enabled": "1"})
    assert response.status_code == 403
    with app.app_context():
        assert feature_switches.is_enabled("two_factor") is False


# ---- 電子獎狀 ----

def test_hidden_certificate_has_no_entries_and_urls_do_not_break(app):
    chief = login(app, "chief")
    dashboard = page(chief, "/staff/dashboard")
    assert "電子獎狀" not in dashboard  # P1-16：不再寫「電子獎狀功能目前關閉」，也不顯示獎狀卡
    for path in ("/staff/certificates", "/staff/certificates/new", "/staff/certificates/batch", "/certificates/1"):
        html = page(chief, path)
        assert "此功能目前未開放" in html and "回我的工作台" in html
    assert "電子獎狀" not in page(chief, "/help")
    with app.app_context():
        record_id = Portfolio.query.one().id
    student = login(app, "stu")
    form = page(student, f"/student/portfolio/{record_id}/edit")
    assert "申請電子獎狀" not in form and 'id="certificate-title"' not in form
    # 直接送出申請也不會改資料
    student.post(f"/student/portfolio/{record_id}/certificate")
    with app.app_context():
        assert AwardCertificate.query.one().status == "pending"


def test_hidden_certificate_keeps_other_staff_and_student_pages_working(app):
    chief = login(app, "chief")
    for path in ("/staff/dashboard", "/staff/forms", "/staff/activity", "/notifications", "/account/password"):
        page(chief, path)
    student = login(app, "stu")
    for path in ("/student/portfolio", "/notifications", "/account/password"):
        page(student, path)
    assert "查詢" in page(app.test_client(), "/verify")  # 紙本上的驗證網址隱藏期間仍可查驗


def test_open_certificate_restores_entries_and_counts_pending(app):
    switch(app, "e_certificate", True)
    chief = login(app, "chief")
    dashboard = page(chief, "/staff/dashboard")
    assert "1 件電子獎狀待核准" in dashboard  # P1-16：件數算進電子獎狀
    assert 'href="/staff/certificates"' in dashboard  # 側欄與常用工作都有入口
    assert "此功能目前未開放" not in page(chief, "/staff/certificates")
    assert "電子獎狀" in page(chief, "/help")


# ---- 雙重驗證 ----

def enroll(app, username):
    with app.app_context():
        user = User.query.filter_by(username=username).one()
        secret = pyotp.random_base32()
        two_factor.enable(user, secret, pyotp.TOTP(secret).now())
        db.session.commit()


def logged_in(client):
    with client.session_transaction() as current:
        return current.get("user_id")


def test_hidden_two_factor_skips_code_hides_entries_and_keeps_secret(app):
    enroll(app, "chief")
    client = app.test_client()
    response = client.post("/login", data={"username": "chief", "password": "pw"})
    assert "/login/two-factor" not in response.headers["Location"]
    assert logged_in(client) is not None  # 只要帳號密碼就登入
    assert "雙重驗證" not in page(client, "/staff/dashboard")  # 帳號選單沒有入口
    html = page(client, "/account/two-factor")
    assert "此功能目前未開放" in html
    assert "/login" in client.get("/login/two-factor").headers["Location"]
    admin = login(app, "adm")
    accounts = page(admin, "/admin/accounts")
    assert "重設雙重驗證" not in accounts
    with app.app_context():
        chief_id = User.query.filter_by(username="chief").one().id
    response = admin.post(f"/admin/accounts/{chief_id}/reset-two-factor")
    assert response.status_code == 200 and "此功能目前未開放" in response.get_data(as_text=True)
    with app.app_context():
        assert User.query.filter_by(username="chief").one().two_factor_enabled  # 金鑰保留，沒有被重設


def test_open_two_factor_asks_for_code_again(app):
    enroll(app, "chief")
    switch(app, "two_factor", True)
    client = app.test_client()
    response = client.post("/login", data={"username": "chief", "password": "pw"})
    assert response.headers["Location"].endswith("/login/two-factor")
    assert logged_in(client) is None
    student = login(app, "stu")  # 沒有設定、不是學校信箱：照原規定不用驗證碼
    assert 'href="/account/two-factor"' in page(student, "/notifications")


# ---- 系統效能：省效能模式（2026-11-26）----

def test_perf_saver_is_off_by_default_so_squares_keep_animating(app):
    with app.app_context():
        assert feature_switches.is_enabled("perf_saver") is False
    for username in ("stu", "chief", "adm"):
        html = login(app, username).get(
            {"stu": "/notifications", "chief": "/staff/dashboard", "adm": "/admin/dashboard"}[username]).get_data(as_text=True)
        assert "data-perf-saver" not in html.split("<head>")[0]
    assert "data-perf-saver" not in page(app.test_client(), "/login").split("<head>")[0]


def test_perf_saver_on_applies_to_every_role_and_public_pages_then_off_restores(app):
    switch(app, "perf_saver", True)
    pages = [(login(app, "stu"), "/notifications"), (login(app, "chief"), "/staff/dashboard"),
             (login(app, "adm"), "/admin/feature-switches"), (app.test_client(), "/login"), (app.test_client(), "/")]
    for client, path in pages:
        head = page(client, path).split("<head>")[0]
        assert 'data-perf-saver="on" data-perf="lite"' in head, path
    switch(app, "perf_saver", False)
    for client, path in pages:
        assert "data-perf-saver" not in page(client, path).split("<head>")[0], path
    with app.app_context():
        logs = [log.detail_json for log in AuditLog.query.filter_by(action="system.perf_saver_switch")]
    assert logs == [{"from": False, "to": True}, {"from": True, "to": False}]


def test_only_the_admin_switch_stops_background_squares():
    # 背景方塊只有 data-perf-saver（管理員開關）會停；自動降級 data-perf="lite" 不准停（見 test_perf_guard.py）
    import re
    from pathlib import Path
    static = Path(__file__).resolve().parents[1] / "app" / "static"
    css = re.sub(r"/\*.*?\*/", "", (static / "css" / "bg-squares.css").read_text(encoding="utf-8"), flags=re.S)
    stops = [sel.strip() for sel, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css)
             if ".bg-squares" in sel and "animation: none" in body]
    assert any("data-perf-saver" in sel for sel in stops)
    assert not any('data-perf="lite"' in sel for sel in stops)
    js = (static / "js" / "perf-guard.js").read_text(encoding="utf-8")
    assert "data-perf-saver" in js and 'setAttribute("data-perf-saver"' not in js  # 只有伺服器能打開，前端自動降級不會加
