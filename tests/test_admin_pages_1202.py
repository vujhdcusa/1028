"""12-02 使用者（審核時用電腦展示管理頁）：系統維護與帳號管理精簡。僅為測試資料。

- 系統維護：第一屏只放狀態、切換（有確認）、最近的維護紀錄；功能總覽預設收起，有篩選條件時自動展開。
- 帳號管理：每列看得到的動作最多 2 個（重設密碼或解除鎖定＋「更多」），其他收進「更多」；
  整頁只有「新增帳號」是實心主要按鈕；危險動作（停用、重設雙重驗證、拿掉身分組）都有 data-confirm；
  管理員頁面的 .button--quiet 不再被填成卡片底色。
"""
import re
from pathlib import Path

import pytest

from app import create_app
from app.extensions import db
from app.models import User

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def app():
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True, "WTF_CSRF_ENABLED": False})
    with app.app_context():
        db.create_all()
        for name, role, display in [("pg-admin", "admin", "測試管理員"), ("pg-teacher", "teacher", "測試導師甲"),
                                    ("pg-staff", "staff", "測試科辦乙")]:
            user = User(username=name, display_name=display, role=role)
            user.set_password("pw-Test-1234")
            db.session.add(user)
        db.session.commit()
    return app


def login(app):
    client = app.test_client()
    client.post("/login", data={"username": "pg-admin", "password": "pw-Test-1234"})
    return client


def row_of(html, user_id):
    return html.split(f'id="account-{user_id}"')[1].split("</li>\n")[0]


# ---- 系統維護 ----

def test_maintenance_features_collapsed_by_default_and_open_when_filtered(app):
    client = login(app)
    html = client.get("/admin/maintenance").get_data(as_text=True)
    assert re.search(r'<details class="maint-features" data-features>', html)  # 沒有 open
    assert "還沒有切換過維護狀態" in html and "data-maintenance-recent" in html
    for query in ("?q=獎懲", "?role=T"):
        filtered = client.get("/admin/maintenance" + query).get_data(as_text=True)
        assert '<details class="maint-features" data-features open>' in filtered


def test_maintenance_recent_log_lists_switches_and_confirm_is_kept(app):
    client = login(app)
    client.post("/admin/maintenance/switch", data={"on": "1"})
    client.post("/admin/maintenance/switch", data={"on": "0"})
    html = client.get("/admin/maintenance").get_data(as_text=True)
    recent = html.split("data-maintenance-recent")[1].split("</div>")[0]
    assert recent.count("<li>") == 2 and "切換成<b>維護中</b>" in recent and "<b>恢復開放</b>" in recent
    assert "action=system.maintenance_switch" in recent
    assert 'data-confirm="切換成系統維護中？' in html


# ---- 帳號管理 ----

def test_accounts_rows_show_at_most_two_actions_and_rest_in_more(app):
    client = login(app)
    with app.app_context():
        teacher_id = User.query.filter_by(username="pg-teacher").one().id
    html = client.get("/admin/accounts").get_data(as_text=True)
    row = row_of(html, teacher_id)
    before_more = row.split('<details class="account-pop account-more"')[0]
    # 看得到的：重設密碼＋「更多」；停用、編輯信箱、身分組都在「更多」裡
    assert before_more.count("<button") == 1 and "data-reset-password" in before_more
    more = row.split('<details class="account-pop account-more"')[1]
    for text in ("儲存信箱", "data-identity-groups", "給科辦身分", "停用"):
        assert text in more, text
    assert 'data-confirm="確定要停用 測試導師甲' in more
    assert "<details" not in more  # 「更多」裡不再折疊包折疊


def test_accounts_page_has_single_primary_button(app):
    html = login(app).get("/admin/accounts").get_data(as_text=True)
    main = html.split('class="work-shell')[1]
    primary = re.findall(r'class="button(?: [a-z_-]+)*"', main)
    solid = [c for c in primary if "button--quiet" not in c and "button--line" not in c and "button--small" not in c]
    # 只有「新增帳號」的 summary 是實心（class="button account-pop__toggle"）
    assert solid == ['class="button account-pop__toggle"'], solid
    assert "data-account-add" in main and "新增帳號" in main


def test_admin_quiet_button_is_transparent_only_for_admin():
    css = (ROOT / "app/static/css/student-v2/shell.css").read_text(encoding="utf-8")
    assert '[data-ui="student-v2"][data-staff-ui="admin"] .button--quiet { background: transparent; }' in css
    # 其他角色的規則沒動
    assert '[data-ui="student-v2"] .button--quiet { background: var(--card);' in css


# ---- 12-03 使用者：身分篩選多一顆「主任」 ----

def test_accounts_role_filter_has_chief_button(app):
    with app.app_context():
        for name, title in (("pg-chief", "主任"), ("pg-assistant", "科助")):
            person = User(username=name, display_name="測試" + title, role="staff", job_title=title)
            person.set_password("pw-Test-1234")
            db.session.add(person)
        db.session.commit()
    client = login(app)
    html = client.get("/admin/accounts").get_data(as_text=True)
    bar = html.split('aria-label="依角色篩選"')[1].split("</nav>")[0]
    assert re.search(r"主任 <b>1</b>", bar)                       # 只算職稱是主任的
    assert re.search(r"科辦 <b>3</b>", bar)                       # 科辦仍是全部科辦
    assert bar.index("科辦 <b>") < bar.index("主任 <b>") < bar.index("管理員 <b>")
    picked = client.get("/admin/accounts?role=staff&job_title=主任").get_data(as_text=True)
    picked_bar = picked.split('aria-label="依角色篩選"')[1].split("</nav>")[0]
    current = re.findall(r'is-current" href="[^"]*"[^>]*>([^<]+) <b>', picked_bar)
    assert [name.strip() for name in current] == ["主任"]          # 只有「主任」亮，科辦不亮
    assert "測試主任" in picked and "測試科助" not in picked.split('id="account-list"')[-1]


def test_accounts_chief_button_hidden_when_no_chief(app):
    client = login(app)
    html = client.get("/admin/accounts").get_data(as_text=True)
    bar = html.split('aria-label="依角色篩選"')[1].split("</nav>")[0]
    assert "主任 <b>" not in bar                                   # 0 筆不列，和其他身分一致
