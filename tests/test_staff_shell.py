"""教職員端共用版型（2026-11-24 第 6 項）：側欄、頁面外框元件、友善錯誤頁。僅為測試資料。"""
import re
import sqlite3
from pathlib import Path

import pytest
from flask import render_template_string

from app import create_app
from app.extensions import db
from app.models import SystemSetting, User
from app.services.e_certificate_switch import KEY

ROOT = Path(__file__).resolve().parents[1]
CSS = ROOT / "app" / "static" / "css" / "staff-shell.css"
JS = ROOT / "app" / "static" / "js" / "staff-shell.js"


def shell_app(*, e_cert=True, **extra):
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True,
                      "WTF_CSRF_ENABLED": False, **extra})
    with app.app_context():
        db.create_all()
        if e_cert:
            db.session.add(SystemSetting(key=KEY, value="1"))  # 開關打開，側欄也不能出現電子獎狀
        for username, role, title in (
            ("st-student", "student", None), ("st-teacher", "teacher", None),
            ("st-staff", "staff", "科助"), ("st-chief", "staff", "主任"), ("st-admin", "admin", None),
        ):
            user = User(username=username, display_name=f"測試{role}", role=role, job_title=title)
            user.set_password("test-password")
            db.session.add(user)
        db.session.commit()
    return app


def login(client, username):
    client.post("/login", data={"username": username, "password": "test-password"})
    return client


def sidebar_of(html):
    assert '<aside class="sidebar"' in html, "找不到側欄"
    return html.split('<aside class="sidebar"', 1)[1].split("</aside>", 1)[0]


def labels_of(side):
    return [re.sub(r"<[^>]+>", "", m).strip() for m in re.findall(r'<a class="sidebar__link[^"]*"[^>]*>(.*?)</a>', side, re.S)]


ROLES = [
    # 12-23：導師、科辦、主任的側欄都加「Agent 照什麼規則做」（唯讀的規則公開頁），排在查各校配分後面
    # 11-29：導師側欄新增「自傳與履歷」大類（學生自傳、實習履歷），放在班級照護與資源中間
    ("st-teacher", "/teacher/dashboard", ["工作台", "學生名單", "畢業門檻", "目標校系", "升學統計", "學期回顧", "學生自傳", "實習履歷", "表單下載", "查各校配分", "Agent 照什麼規則做", "行事曆"]),
    # 2026-11-26 主任端走查：轉科案件改成側欄一項；科助「全年級學生」、主任「導師權限」是同日其他對話加的
    ("st-staff", "/staff/dashboard", ["工作台", "年級總覽", "達成率與預警", "全年級學生", "匯入全班缺曠", "升學統計", "轉學生", "轉科案件", "發布公告", "表單管理", "操作紀錄", "查各校配分", "Agent 照什麼規則做", "行事曆"]),
    ("st-chief", "/staff/dashboard", ["工作台", "年級總覽", "達成率與預警", "全年級學生", "學期回顧", "匯入全班缺曠", "升學統計", "轉學生", "轉科案件", "導師班級", "科助權限", "導師權限", "發布公告", "表單管理", "操作紀錄", "查各校配分", "Agent 照什麼規則做", "行事曆"]),
]


@pytest.mark.parametrize("username", ["st-teacher", "st-staff", "st-chief", "st-admin"])
def test_staff_calendar_link_in_sidebar_opens_shared_calendar(username):
    # 11-24 使用者：行事曆每個使用者都能用；教職員從側欄進共用的 /calendar
    client = login(shell_app().test_client(), username)
    page = client.get("/calendar")
    assert page.status_code == 200
    side = sidebar_of(page.get_data(as_text=True))
    assert "行事曆" in labels_of(side)
    current = re.search(r'<a class="sidebar__link[^"]*"[^>]*aria-current="page"[^>]*>(.*?)</a>', side, re.S)
    assert current and re.sub(r"<[^>]+>", "", current.group(1)).strip() == "行事曆"


@pytest.mark.parametrize("username,path,expected", ROLES)
def test_staff_roles_get_grouped_sidebar_with_current_page_marked(username, path, expected):
    client = login(shell_app().test_client(), username)
    html = client.get(path).get_data(as_text=True)
    side = sidebar_of(html)
    assert labels_of(side) == expected
    assert 'class="sidebar__group"' in side and 'class="sidebar__group-title"' in side  # 兩層：大類＋子項目
    assert side.count('aria-current="page"') == 1
    current = re.search(r'<a class="sidebar__link[^"]*"[^>]*aria-current="page"[^>]*>(.*?)</a>', side, re.S)
    assert re.sub(r"<[^>]+>", "", current.group(1)).strip() == "工作台"
    assert "電子獎狀" not in side  # 已整個拿掉，開關打開也不顯示
    assert 'data-sidebar-collapse' in side  # 底部收合鈕
    assert '<svg' in side  # 大類圖示


def test_admin_sidebar_groups_all_management_links_without_e_certificate():
    client = login(shell_app().test_client(), "st-admin")
    html = client.get("/admin/dashboard").get_data(as_text=True)
    side = sidebar_of(html)
    titles = re.findall(r'class="sidebar__group-title"[^>]*>.*?<span class="sidebar__group-name">(.*?)</span>', side, re.S)
    assert titles == ["AI 與 Agent", "帳號與角色", "課程與升學", "資料與紀錄", "系統設定"]  # 11-28 G1：AI 相關頁面集中成一類
    labels = labels_of(side)
    for label in ("系統總覽", "帳號管理", "導師班級", "課程規則", "二技升學校系", "升學管道與簡章 Agent", "OCR 辨識設定",
                  "檔案存放設定", "操作紀錄", "AI 設定", "年級總覽"):
        assert label in labels
    assert "電子獎狀" not in side and "專題規則" not in side
    assert re.sub(r"<[^>]+>", "", re.search(r'aria-current="page"[^>]*>(.*?)</a>', side, re.S).group(1)).strip() == "系統總覽"


def test_current_page_follows_url_even_when_page_passes_another_label():
    client = login(shell_app().test_client(), "st-chief")
    side = sidebar_of(client.get("/staff/students").get_data(as_text=True))
    current = re.search(r'<a class="sidebar__link[^"]*"[^>]*aria-current="page"[^>]*>(.*?)</a>', side, re.S)
    assert re.sub(r"<[^>]+>", "", current.group(1)).strip() == "全年級學生"


def test_topbar_has_drawer_button_account_font_switch_and_logout_for_all_staff_roles():
    for username, path in (("st-teacher", "/teacher/dashboard"), ("st-staff", "/staff/dashboard"),
                           ("st-chief", "/staff/dashboard"), ("st-admin", "/admin/dashboard")):
        html = login(shell_app().test_client(), username).get(path).get_data(as_text=True)
        top = html[html.index('<header class="topbar"'):html.index("</header>")]
        assert 'data-sidebar-open' in top and 'aria-controls="staff-sidebar"' in top and 'aria-expanded="false"' in top
        # 字體大小等設定和學生端同一組，由 js/student-v2.js 插進帳號選單（2026-11-25），上方細列不放
        assert 'class="account-menu__panel"' in top and 'class="font-switch"' not in top
        assert ">登出</button>" in top
        assert 'id="staff-sidebar"' in html and 'data-sidebar-scrim' in html


def test_head_restores_sidebar_state_before_drawing_for_staff_only():
    app = shell_app()
    staff_head = login(app.test_client(), "st-teacher").get("/teacher/dashboard").get_data(as_text=True).split("</head>")[0]
    assert 'localStorage.getItem("staff-sidebar")' in staff_head
    assert "css/staff-shell.css" in staff_head
    student = login(app.test_client(), "st-student").get("/student/dashboard").get_data(as_text=True)
    assert "staff-sidebar" not in student and "staff-shell.css" not in student and "staff-shell.js" not in student
    assert 'class="sidebar"' not in student and "masthead--student" in student  # 學生端版型不動


def test_logged_out_pages_keep_public_header():
    html = shell_app().test_client().get("/login").get_data(as_text=True)
    assert '<header class="masthead">' in html and "sidebar" not in html.split("<main")[0].replace("staff-sidebar", "")


def test_shell_assets_follow_design_rules():
    css = CSS.read_text(encoding="utf-8")
    assert re.search(r"\.sidebar__scroll\s*\{[^}]*overflow-y:\s*auto", css)  # 側欄獨立捲動
    assert "@media (max-width: 900px)" in css and "translateX(calc(-100% - 16px))" in css  # 手機改抽屜
    assert "prefers-reduced-motion" in css
    assert "linear-gradient" not in css  # 不用漸層長條
    assert "backdrop-filter" in css and "var(--glass-line" in css  # 跟學生端同一套液態玻璃（使用者 11-24 要求）
    assert "border-radius: 999px" in css and "cubic-bezier(.3, 1.8, .4, 1)" in css  # 圓形控制項與水滴按壓
    assert "3px 3px 0" not in css and "1.5px solid var(--ink)" not in css  # 不用硬陰影與粗墨框
    js = JS.read_text(encoding="utf-8")
    assert '"staff-sidebar"' in js and "Escape" in js and "data-sidebar-collapse" in js


def test_page_frame_macros_render_title_note_filter_counts_and_empty_state():
    app = shell_app()
    with app.test_request_context("/"):
        html = render_template_string(
            '{% from "partials/page_frame.html" import page_head, status_filter, empty_state %}'
            '{% call page_head("待審清單", "學生送來、等你看的備審資料。") %}<a class="button" href="#">匯出</a>{% endcall %}'
            '{{ status_filter([("all", "全部", 7, "/x"), ("wait", "待審", 3, "/x?s=wait"), ("back", "已退回", 0, "/x?s=back")], "wait") }}'
            '{{ empty_state("目前沒有待審資料", "學生送審後會出現在這裡。", ("回工作台", "/teacher/dashboard")) }}')
    assert '<h1>待審清單</h1>' in html and "學生送來、等你看的備審資料。" in html and "匯出" in html
    assert html.count('class="statusbar__item"') + html.count('class="statusbar__item is-current"') == 3
    assert re.search(r'is-current"[^>]*aria-current="true"[^>]*>待審\s*<b>3</b>', html)
    assert "<b>0</b>" in html
    assert 'class="empty-state"' in html and "目前沒有待審資料" in html and 'href="/teacher/dashboard"' in html


def test_not_found_page_for_staff_is_friendly_and_points_to_their_workbench():
    client = login(shell_app().test_client(), "st-teacher")
    response = client.get("/teacher/這頁不存在")
    html = response.get_data(as_text=True)
    assert response.status_code == 404
    assert "找不到這一頁" in html and '<aside class="sidebar"' in html
    assert 'href="/teacher/dashboard"' in html.split("<main", 1)[1]  # 回自己的工作台，不是回首頁


def test_other_roles_dashboard_redirects_to_own_dashboard():
    # 2026-11-26 主任端走查：同一個瀏覽器換帳號後按「上一頁」回到別人的工作台網址，直接帶回自己的工作台，不顯示「沒有權限」
    client = login(shell_app().test_client(), "st-chief")
    for path in ("/teacher/dashboard", "/admin/dashboard", "/student/dashboard"):
        response = client.get(path)
        assert response.status_code == 302, path
        assert response.headers["Location"].endswith("/staff/dashboard"), path


def test_forbidden_page_explains_who_can_open_it():
    client = login(shell_app().test_client(), "st-staff")
    response = client.get("/admin/accounts")
    html = response.get_data(as_text=True)
    assert response.status_code in (401, 403)
    assert "沒有權限" in html or "請先登入" in html
    assert 'href="/staff/dashboard"' in html.split("<main", 1)[1]


def test_server_error_page_is_friendly_and_hides_details():
    app = shell_app(PROPAGATE_EXCEPTIONS=False)

    @app.route("/boom")
    def boom():
        raise RuntimeError("secret-internal-detail")

    client = login(app.test_client(), "st-teacher")
    response = client.get("/boom")
    html = response.get_data(as_text=True)
    assert response.status_code == 500
    assert "系統暫時出了問題" in html and "secret-internal-detail" not in html and "Traceback" not in html
    assert '<aside class="sidebar"' in html
    json_response = client.get("/boom", headers={"Accept": "application/json"})
    assert json_response.status_code == 500 and json_response.get_json()["error"] == "系統暫時出了問題"


@pytest.mark.parametrize("hold", [
    ("BEGIN IMMEDIATE",),  # 另一個寫入還沒提交：紀錄新增那一步就失敗
    ("BEGIN", "SELECT count(*) FROM users"),  # 別人只是在讀：提交那一步失敗
], ids=["writer", "reader"])
def test_meeting_list_shows_friendly_error_when_database_is_locked(tmp_path, hold):
    """2026-11-30 巡檢：名單頁開頁要寫操作紀錄，資料庫被另一條連線鎖住時寫不進去回 500；
    錯誤頁自己又因為交易沒復原而壞掉，畫面只剩英文 Internal Server Error。紀錄寫不進去仍不給看名單。"""
    path = (tmp_path / "locked.db").as_posix()
    app = shell_app(PROPAGATE_EXCEPTIONS=False, SQLALCHEMY_DATABASE_URI=f"sqlite:///{path}",
                    SQLALCHEMY_ENGINE_OPTIONS={"connect_args": {"timeout": 0.2}})
    client = login(app.test_client(), "st-chief")
    assert client.get("/staff/meeting/list?metric=students").status_code == 200
    holder = sqlite3.connect(path, isolation_level=None)
    try:
        for statement in hold:
            holder.execute(statement).fetchall()
        response = client.get("/staff/meeting/list?metric=students")
        other = sqlite3.connect(path, timeout=0.2)
        other.execute("SELECT count(*) FROM users").fetchall()  # 失敗的請求沒有把鎖留下來
        other.close()
    finally:
        holder.close()
    html = response.get_data(as_text=True)
    assert response.status_code == 500
    assert "系統暫時出了問題" in html and "database is locked" not in html
    assert "data-meeting-members" not in html  # 沒留下紀錄就不顯示名單
    assert client.get("/staff/meeting/list?metric=students").status_code == 200  # 放開後恢復


def test_topbar_is_tidy_logout_inside_account_menu_like_before():
    """2026-11-25 使用者：頁首太亂，登出放回頭像選單（跟原版一樣）；選單位置切換也收進頭像選單。"""
    for username, path in (("st-teacher", "/teacher/dashboard"), ("st-staff", "/staff/dashboard"),
                           ("st-chief", "/staff/dashboard"), ("st-admin", "/admin/dashboard")):
        html = login(shell_app().test_client(), username).get(path).get_data(as_text=True)
        top = html[html.index('<header class="topbar"'):html.index("</header>")]
        direct, panel = top.split('class="account-menu"', 1)  # 直接露出的工具列 / 頭像選單
        assert "登出" not in direct and 'class="topbar__logout' not in top  # 上方列不再有獨立登出
        assert panel.count(">登出</button>") == 1 and "account-menu__item--out" in panel
        assert 'action="/logout"' in panel
        assert "data-side-toggle" not in direct and "data-side-toggle" in panel
        assert 'class="topbar__menu-text"' not in top and 'aria-label="開啟選單"' in top
        assert 'localStorage.getItem("staff-sidebar-side")' in html.split("</head>")[0]
    css = CSS.read_text(encoding="utf-8")
    assert 'html[data-sidebar-side="right"] .sidebar' in css and "translateX(calc(100% + 16px))" in css
    assert '"staff-sidebar-side"' in JS.read_text(encoding="utf-8")


def test_new_admin_pages_join_the_sidebar_only_when_their_routes_exist():
    # 11-24 第 5 項（批次新增學生、AI 執行紀錄）已合併，兩個路由都存在，側欄要出現且連得到
    app = shell_app()
    client = login(app.test_client(), "st-admin")
    side = sidebar_of(client.get("/admin/dashboard").get_data(as_text=True))
    assert "批次新增學生" in labels_of(side) and "AI 執行紀錄與額度" in labels_of(side)  # 11-28 G7 改名
    for url in ("/admin/accounts/batch-students", "/admin/ai-runs"):
        assert client.get(url).status_code == 200


def test_file_inputs_stay_visible_on_staff_pages():
    css = CSS.read_text(encoding="utf-8")
    assert re.search(r'html\[data-staff-ui\]\[data-ui\] input\[type="file"\][^{]*\{[^}]*clip-path: none', css)


# ===== W9：側欄與內容區之間的分隔線可拖拉調整寬度（2026-11-25） =====
@pytest.mark.parametrize("username,path", [("st-teacher", "/teacher/dashboard"), ("st-staff", "/staff/dashboard"),
                                           ("st-chief", "/staff/dashboard"), ("st-admin", "/admin/dashboard")])
def test_sidebar_resizer_is_a_focusable_separator_for_every_staff_role(username, path):
    html = login(shell_app().test_client(), username).get(path).get_data(as_text=True)
    tag = re.search(r'<div[^>]*data-sidebar-resizer[^>]*>', html)
    assert tag, "找不到分隔線"
    tag = tag.group(0)
    for needle in ('role="separator"', 'aria-orientation="vertical"', 'tabindex="0"', 'aria-controls="staff-sidebar"',
                   'aria-valuemin="208"', 'aria-valuemax="480"', "aria-valuenow=", "aria-label="):
        assert needle in tag, needle
    assert "sidebar-resizer" in tag


def test_student_pages_have_no_sidebar_resizer():
    student = login(shell_app().test_client(), "st-student").get("/student/dashboard").get_data(as_text=True)
    assert "data-sidebar-resizer" not in student and "staff-sidebar-width" not in student


def test_head_restores_saved_sidebar_width_before_drawing():
    head = login(shell_app().test_client(), "st-teacher").get("/teacher/dashboard").get_data(as_text=True).split("</head>")[0]
    assert 'localStorage.getItem("staff-sidebar-width")' in head and "--sb-w-user" in head


def test_resizer_css_cursor_limits_and_hidden_when_collapsed_or_drawer():
    css = CSS.read_text(encoding="utf-8")
    assert re.search(r"\.sidebar-resizer\s*\{[^}]*cursor:\s*col-resize", css)
    assert "--sb-w-user" in css and "data-sb-resized" in css
    assert re.search(r'html\[data-sidebar="collapsed"\] \.sidebar-resizer\s*\{[^}]*display:\s*none', css)  # 收合時不顯示
    drawer = css.split("@media (max-width: 900px)")[-1]
    assert ".sidebar-resizer" in css.split("@media (max-width: 900px)", 1)[1] or ".sidebar-resizer" in drawer  # 抽屜不顯示
    assert re.search(r"@media \(max-width: 900px\)\s*\{[^}]*\.sidebar-resizer\s*\{\s*display:\s*none", css, re.S)
    assert "touch-action: none" in css


def test_resizer_js_drag_keyboard_doubleclick_and_safe_storage():
    js = JS.read_text(encoding="utf-8")
    assert '"staff-sidebar-width"' in js and "data-sidebar-resizer" in js
    assert "pointerdown" in js and "setPointerCapture" in js and "dblclick" in js
    assert "ArrowLeft" in js and "ArrowRight" in js and "Home" in js and "End" in js
    assert "aria-valuenow" in js
    assert "MIN_W = 208" in js and "MAX_W = 480" in js
    assert "const write = " in js and "try {" in js  # 讀寫都包在 try/catch


def test_chief_dashboard_has_own_title_and_attention_cards():
    # 2026-11-26 主任端走查：主任登入不再顯示「科辦工作台」，也不是只把側欄再列一次
    html = login(shell_app().test_client(), "st-chief").get("/staff/dashboard").get_data(as_text=True)
    main = html.split("<main", 1)[1]
    assert "<h1>主任工作台</h1>" in main and "科辦工作台" not in main
    assert "data-staff-attention" in main and "/staff/students?status=gap" in main
    staff = login(shell_app().test_client(), "st-staff").get("/staff/dashboard").get_data(as_text=True)
    assert "<h1>科辦工作台</h1>" in staff and "data-staff-attention" not in staff
