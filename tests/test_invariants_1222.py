"""2026-12-22 隱含規則（不管怎麼操作都必須成立的條件）逐條寫成測試。

每一條都掃過整個系統的網址或程式，不是只挑一兩個例子。新增網址、改權限時這裡會跟著檢查；
規則真的要改，請連同下面的名單一起改，並在開發日誌寫明原因。（僅為測試資料）
"""
import re
from pathlib import Path

from app.extensions import db
from app.models import AuditLog, Portfolio, User
from app.services import ai_privacy
from tests.test_student_portfolio import login, portfolio_app

# 規則 1 的名單：沒登入也能開的頁面，只有這些。
PUBLIC_PAGES = {
    "/", "/health", "/login", "/admin/login", "/privacy", "/verify", "/proposal-preview",
    "/forgot-password", "/forgot-password/code", "/forgot-password/backup", "/forgot-password/new",
    "/account/backup-email/verify/<token>",
    # 下面兩頁沒登入時只會顯示「此功能目前未開放」
    "/account/two-factor", "/account/password",
}
# 規則 3 目前已知還沒做到的網址。修正在分支 claude/p1222-attack-fix（dfe7c9b1），合併後把這一行清空。
POST_WITHOUT_TOKEN_GAPS = {"/login"}
APP_DIR = Path(__file__).resolve().parents[1] / "app"


def _rules(app):
    return [rule for rule in app.url_map.iter_rules() if rule.endpoint != "static"]


def _fill(rule, value="1"):
    return re.sub(r"<(?:[a-z]+(?:\([^)]*\))?:)?[a-zA-Z_]+>", str(value), rule.rule)


def _status(client, method, url, **kwargs):
    return getattr(client, method)(url, **kwargs).status_code


# 規則 1：沒登入只能開公開頁，其他一律進不去
def test_rule01_anonymous_can_only_open_public_pages(tmp_path):
    app = portfolio_app(tmp_path)
    client = app.test_client()
    opened = {rule.rule for rule in _rules(app) if "GET" in rule.methods and _status(client, "get", _fill(rule)) == 200}
    # 名單以外的頁面一頁都不能開；忘記密碼那幾頁要走到那一步才會開，所以只要求「不能多」
    assert opened <= PUBLIC_PAGES, opened - PUBLIC_PAGES
    assert {"/", "/login", "/privacy", "/health"} <= opened


# 規則 2：學生開不了導師、科辦、管理員的任何頁面
def test_rule02_student_cannot_open_any_staff_page(tmp_path):
    app = portfolio_app(tmp_path)
    client = app.test_client()
    login(client)
    opened = {rule.rule for rule in _rules(app)
              if "GET" in rule.methods and re.match(r"/(admin|staff|teacher)", rule.rule)
              and _status(client, "get", _fill(rule)) == 200}
    assert opened == {"/admin/login"}


# 規則 3：沒帶驗證權杖的送出一律回 400（跨站偽造請求擋得住）
def test_rule03_post_without_token_is_rejected_everywhere(tmp_path):
    app = portfolio_app(tmp_path)
    app.testing = False  # 測試模式會跳過權杖檢查，這裡要照正式站的行為驗
    client = app.test_client()
    accepted = {rule.rule for rule in _rules(app)
                if "POST" in rule.methods and _status(client, "post", _fill(rule), data={"x": "1"}) != 400}
    assert accepted == POST_WITHOUT_TOKEN_GAPS


# 規則 4：學生開任何一個網址都不會讓系統出錯（不回 500）
def test_rule04_student_never_gets_server_error(tmp_path):
    app = portfolio_app(tmp_path)
    client = app.test_client()
    login(client)
    broken = [rule.rule for rule in _rules(app) if "GET" in rule.methods and _status(client, "get", _fill(rule)) >= 500]
    assert broken == []


# 規則 5：別的學生看不到、也改不動我的經歷
def test_rule05_other_student_cannot_read_or_change_my_record(tmp_path):
    app = portfolio_app(tmp_path)
    mine = app.test_client()
    login(mine)
    mine.post("/student/portfolio", data={"title": "我的經歷", "category": "service", "description": "僅為測試資料"})
    with app.app_context():
        record = Portfolio.query.one()
        record_id, before = record.id, (record.title, record.status, record.description, record.deleted_at)
        audit_before = AuditLog.query.count()
    other = app.test_client()
    login(other, "other")
    rules = [rule for rule in _rules(app) if "portfolio_id" in rule.rule]
    assert len(rules) >= 8
    for rule in rules:
        url = _fill(rule, record_id)
        if "GET" in rule.methods:
            assert _status(other, "get", url) in (403, 404), url
        if "POST" in rule.methods:
            assert _status(other, "post", url, data={"title": "被改掉", "category": "service", "kind": "service"}) in (400, 403, 404), url
    with app.app_context():
        record = db.session.get(Portfolio, record_id)
        assert (record.title, record.status, record.description, record.deleted_at) == before
        assert Portfolio.query.count() == 1
        assert not record.submissions and not record.evidence_items
        assert AuditLog.query.count() >= audit_before  # 紀錄只會多不會少


# 規則 6：刪除只是標記，資料還在，而且一定留下操作紀錄
def test_rule06_delete_keeps_row_and_leaves_audit_log(tmp_path):
    app = portfolio_app(tmp_path)
    client = app.test_client()
    login(client)
    client.post("/student/portfolio", data={"title": "要刪的", "category": "service"})
    with app.app_context():
        record_id = Portfolio.query.one().id
    client.post(f"/student/portfolio/{record_id}/delete")
    with app.app_context():
        record = db.session.get(Portfolio, record_id)
        assert record is not None and record.deleted_at is not None
        assert AuditLog.query.filter_by(action="portfolio.delete", target_id=record_id).count() == 1


# 規則 7：送審過的經歷刪不掉，而且「想刪但被擋」也留紀錄
def test_rule07_submitted_record_cannot_be_deleted(tmp_path):
    app = portfolio_app(tmp_path)
    client = app.test_client()
    login(client)
    client.post("/student/portfolio", data={"title": "送審過的", "category": "service"})
    with app.app_context():
        record_id = Portfolio.query.one().id
    client.post(f"/student/portfolio/{record_id}/submit")
    client.post(f"/student/portfolio/{record_id}/delete")
    with app.app_context():
        assert db.session.get(Portfolio, record_id).deleted_at is None
        assert AuditLog.query.filter_by(action="portfolio.delete_blocked", target_id=record_id).count() == 1


# 規則 8：整個程式沒有任何地方會刪操作紀錄，也沒有刪操作紀錄的網址
def test_rule08_nothing_deletes_audit_logs(tmp_path):
    offenders = []
    for path in APP_DIR.rglob("*.py"):
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            code = line.split("#", 1)[0]
            if re.search(r"AuditLog\b.*\.delete\(|delete\(\s*AuditLog|DELETE\s+FROM\s+audit_logs|audit_logs.*\bdrop\b", code, re.I):
                offenders.append(f"{path.relative_to(APP_DIR)}:{number}")
    assert offenders == []
    app = portfolio_app(tmp_path)
    assert [rule.rule for rule in _rules(app)
            if "audit" in rule.rule and re.search(r"delete|clear|purge|remove", rule.rule)] == []


# 規則 9：密碼不會以原文存進資料庫
def test_rule09_password_is_never_stored_as_typed(tmp_path):
    app = portfolio_app(tmp_path)
    with app.app_context():
        for user in User.query.all():
            assert user.password_hash and "pw" != user.password_hash and not user.password_hash.endswith("pw")
            assert user.check_password("pw") and not user.check_password("PW")
        assert not [column.name for column in User.__table__.columns if column.name in ("password", "plain_password")]


# 規則 10：缺曠相關的字眼一律不送到外部 AI
def test_rule10_attendance_never_leaves_the_site():
    words = ["缺曠", "曠課", "出缺勤", "缺勤", "缺席", "缺課", "未到課", "翹課", "請假", "遲到", "早退",
             "事假", "病假", "公假", "喪假", "生理假", "心理假", "朝會未到", "attendance", "Absence", "ABSENT"]
    for word in words:
        assert ai_privacy.outbound_payload(f"這學期{word} 3 節") == "[已省略敏感內容]", word
        assert ai_privacy.outbound_payload({"備註": f"有{word}紀錄", "title": "志工"}) == {"備註": "[已省略敏感內容]", "title": "志工"}
        assert word not in str(ai_privacy.outbound_payload({f"{word}統計": {"節數": 3}, "items": [f"{word}兩次"]}))


# 規則 11：姓名、學號、電話、地址送外部 AI 前一定遮掉
def test_rule11_personal_data_is_masked_before_leaving():
    sent = ai_privacy.outbound_payload(
        {"name": "王測試", "student_no": "111534199", "phone": "0912345678", "address": "臺北市測試路 1 號",
         "text": "姓名：王測試，學號：111534199，電話 0912-345-678，住址：臺北市中正區測試路100號3樓"},
        known=(("王測試", "學生代號1"), ("111534199", "學號代號1")),
    )
    assert set(sent) == {"text"}
    for secret in ("王測試", "111534199", "0912", "345-678", "測試路100號"):
        assert secret not in sent["text"], secret


# 規則 12：學生的缺曠頁只看得到自己的，網址裡不能指定別人的編號
def test_rule12_student_attendance_pages_take_no_student_id(tmp_path):
    app = portfolio_app(tmp_path)
    pages = [rule.rule for rule in _rules(app) if rule.rule.startswith("/student/") and "attendance" in rule.rule]
    assert pages and all("student_id" not in page and "user_id" not in page for page in pages)


# 規則 13：每一頁都帶安全標頭；登入後的頁面不讓瀏覽器留存
def test_rule13_security_headers_on_every_page(tmp_path):
    app = portfolio_app(tmp_path)
    client = app.test_client()
    for url in ("/", "/login", "/privacy", "/student/portfolio", "/no-such-page"):
        headers = client.get(url).headers
        assert headers.get("X-Content-Type-Options") == "nosniff", url
        assert headers.get("X-Frame-Options") == "SAMEORIGIN", url
    login(client)
    assert "no-store" in client.get("/student/portfolio").headers.get("Cache-Control", "")
