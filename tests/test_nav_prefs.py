"""鉛筆功能（2026-11-29）：學生自己排側欄、手機底部列、「我的檔案」泡泡，排法存資料庫。資料僅為測試資料。"""
import json
import re

from app.extensions import db
from app.models import SystemSetting, User, UserNavPreference
from app.services import nav_prefs
from tests.mobile_browser import browser  # noqa: F401（browser 是 fixture）
from tests.test_cloud_storage_routes import login, make_app

GROUPS = [
    ("首頁", "route", [("首頁", "/student/dashboard", "route")]),
    ("我要升學！", "target", [("目標校系", "/a", "target"), ("推薦排序", "/b", "list"), ("升學時程", "/c", "cal")]),
    ("備審資料", "file", [("備審資料", "/d", "file"), ("自傳", "/e", "book")]),
    ("我的檔案", "folder", [("我的檔案", "/student/my-data", "folder")]),
]


def _app(tmp_path):
    app = make_app(tmp_path)
    with app.app_context():
        db.session.add(SystemSetting(key="show_new_layout", value="1"))
        db.session.commit()
    return app


def _csrf(client):
    with client.session_transaction() as s:
        s.setdefault("csrf_token", "t0ken")
        return s["csrf_token"]


def _post(client, body):
    return client.post("/nav-prefs", data=json.dumps(body), content_type="application/json",
                       headers={"X-CSRFToken": _csrf(client)})


def test_clean_keeps_only_known_things_and_locks_home_and_my_data():
    data = nav_prefs.clean({
        "sidebar_groups": ["備審資料", "亂寫的", "首頁", "備審資料"],
        "sidebar_items": {"我要升學！": ["/c", "/a", "/evil"], "不存在": ["/a"]},
        "sidebar_hidden": ["/b", "/student/dashboard", "/student/my-data", "/nope"],
        "tabs": ["grad", "home", "awards", "x", "mydata"],
        "bubbles": ["作品集", "成績單", "<script>"],
    }, GROUPS, nav_prefs.BUBBLE_LABELS)
    assert data["sidebar_groups"] == ["備審資料", "首頁"]
    assert data["sidebar_items"] == {"我要升學！": ["/c", "/a"]}
    assert data["sidebar_hidden"] == ["/b"]  # 首頁、我的檔案不能藏
    assert data["tabs"] == ["grad", "home", "awards", "mydata"]
    assert data["bubbles"] == ["作品集", "成績單"]


def test_tabs_must_be_exactly_four_otherwise_default():
    data = nav_prefs.clean({"tabs": ["home", "plan"]}, GROUPS, nav_prefs.BUBBLE_LABELS)
    assert data["tabs"] == list(nav_prefs.DEFAULT_TABS)
    assert nav_prefs.tab_keys({"tabs": ["home", "plan", "review", "bad"]}) == list(nav_prefs.DEFAULT_TABS)


def test_apply_sidebar_reorders_hides_and_keeps_new_items():
    prefs = {"sidebar_groups": ["備審資料", "我要升學！"], "sidebar_items": {"我要升學！": ["/c"]},
             "sidebar_hidden": ["/b"]}
    out = nav_prefs.apply_sidebar(GROUPS, prefs)
    assert [g[0] for g in out] == ["備審資料", "我要升學！", "首頁", "我的檔案"]  # 沒排到的接在後面
    assert [i[1] for i in out[1][2]] == ["/c", "/a"]  # /b 藏起來，/a 沒排到接在後面
    assert nav_prefs.apply_sidebar(GROUPS, {}) == GROUPS


def test_bubble_order_and_edit_model():
    bubbles = [(label, "#", "i", "#000", None) for label in nav_prefs.BUBBLE_LABELS]
    out = nav_prefs.bubble_order(bubbles, {"bubbles": ["作品集", "企業實習"]})
    assert [b[0] for b in out][:3] == ["作品集", "企業實習", "成績單"]
    m = nav_prefs.edit_model(GROUPS, {"sidebar_hidden": ["/b"], "tabs": ["awards", "home", "plan", "grad"]})
    items = {i["href"]: i for g in m["groups"] for i in g["items"]}
    assert items["/b"]["shown"] is False and items["/student/dashboard"]["locked"] is True
    assert [t["key"] for t in m["tabs"] if t["on"]] == ["awards", "home", "plan", "grad"]
    assert len(m["tabs"]) == len(nav_prefs.TAB_CHOICES)


def test_save_route_stores_and_page_uses_the_new_order(tmp_path):
    app = _app(tmp_path)
    client = login(app)
    page = client.get("/student/dashboard").get_data(as_text=True)
    assert "data-nav-edit-open" in page and 'id="nav-edit"' in page  # 個人選單的鉛筆鈕與視窗
    res = _post(client, {"data": {"sidebar_groups": ["備審資料"], "sidebar_hidden": ["/student/autobiography"],
                                  "tabs": ["awards", "home", "plan", "grad"], "bubbles": ["作品集"]}})
    assert res.status_code == 200 and res.get_json()["ok"] is True
    with app.app_context():
        user = User.query.filter_by(username="student_syn").one()
        row = UserNavPreference.query.filter_by(user_id=user.id).one()
        assert json.loads(row.data)["by_identity"]["student"]["sidebar_groups"] == ["備審資料"]
    page = client.get("/student/dashboard").get_data(as_text=True)
    side = page.split('id="staff-sidebar"', 1)[1].split("</aside>", 1)[0]
    # 備審資料排到最上面；自傳收起來後只剩一項，變成單一連結
    first = re.findall(r'<a class="sidebar__link[^"]*" href="([^"]+)"', side)[0]
    assert first == "/student/workbench", first
    assert '<span class="sidebar__text">自傳</span>' not in side  # 收起來了
    bar = page.split('class="v3-tabbar', 1)[1]
    assert re.findall(r'data-v3-label="([^"]+)"', bar)[:4] == ["競賽／獎狀", "首頁（我的五年）", "我要升學", "畢業門檻"]
    assert bar.index('作品集') < bar.index('成績單')
    # 恢復預設
    assert _post(client, {"action": "reset"}).get_json()["ok"] is True
    with app.app_context():
        assert UserNavPreference.query.count() == 0


def test_save_route_needs_csrf_token(tmp_path):
    app = _app(tmp_path)
    client = login(app)
    app.testing = False  # 測試模式（和本機 .env 的 CSRF_ENABLED）會略過檢查；這裡打開來看真的會擋
    app.config["CSRF_ENABLED"] = True
    _csrf(client)  # 先讓工作階段有權杖（真的登入時頁面就會產生）
    res = client.post("/nav-prefs", data="{}", content_type="application/json")
    assert res.status_code == 400
    assert _post(client, {"action": "reset"}).status_code == 200


def test_sidebar_has_long_press_sort_and_edit_button_at_the_bottom(tmp_path):
    """11-29 使用者：側欄上長按就能拖曳排序；側欄底下多一顆「編輯選單排列」。"""
    client = login(_app(tmp_path))
    page = client.get("/student/dashboard").get_data(as_text=True)
    nav = re.search(r'<nav class="sidebar__scroll"[^>]*>', page).group(0)
    assert "data-nav-sort" in nav and 'data-url="/nav-prefs"' in nav and "data-prefs=" in nav
    assert "layout-v3/sidebar-sort.js" in page
    foot = page.split('class="sidebar__foot"', 1)[1].split("</div>", 1)[0]
    assert "data-nav-edit-open" in foot and "編輯選單排列" in foot


def test_long_press_drag_in_sidebar_saves_the_new_order(browser, tmp_path):
    """長按「我要升學！」標題拖到最上面，按「儲存」才存；拖完那一下不會被當成點擊收合。"""
    from tests.mobile_browser import open_page
    app = _app(tmp_path)
    client = login(app)
    with open_page(browser, client, "/student/dashboard", width=1280, height=900) as page:
        page.wait_for_timeout(300)

        def post(route):  # 測試工具只轉送 GET；儲存排法的 POST 在這裡轉給測試伺服器
            res = client.post("/nav-prefs", data=route.request.post_data, content_type="application/json")
            route.fulfill(status=res.status_code, body=res.get_data(), headers={"Content-Type": "application/json"})
        page.route("**/nav-prefs", post)
        title = page.locator('[data-sidebar-group="我要升學！"] .sidebar__group-title')
        first = page.locator("#staff-sidebar .sidebar__group").first
        tb, fb = title.bounding_box(), first.bounding_box()
        page.mouse.move(tb["x"] + 20, tb["y"] + 10)
        page.mouse.down()
        page.wait_for_timeout(650)
        page.mouse.move(tb["x"] + 20, fb["y"] + 4, steps=12)
        page.mouse.up()
        page.wait_for_timeout(600)
        order = page.eval_on_selector_all("#staff-sidebar .sidebar__group", "els => els.map(e => e.dataset.sidebarGroup)")
        assert order[0] == "我要升學！", order
        assert page.get_attribute('[data-sidebar-group="我要升學！"] .sidebar__group-title', "aria-expanded") == "true"  # 拖完不會被當成點擊收合
        # 使用者：要多一個儲存功能——拖完先不存，底下出現「儲存／取消」
        assert page.is_visible("[data-sort-bar]") and page.locator(".sb-sort-toast").count() == 0
        page.click("[data-sort-save]")
        page.wait_for_timeout(500)
        assert page.inner_text(".sb-sort-toast.is-on") == "已儲存"
        assert not page.is_visible("[data-sort-bar]")
        page.reload()
        page.wait_for_timeout(300)
        order = page.eval_on_selector_all("#staff-sidebar .sidebar__group", "els => els.map(e => e.dataset.sidebarGroup)")
        assert order[0] == "我要升學！", order  # 存起來了，重新整理還是新順序


def test_long_press_drag_then_cancel_puts_the_order_back(browser, tmp_path):
    from tests.mobile_browser import open_page
    client = login(_app(tmp_path))
    with open_page(browser, client, "/student/dashboard", width=1280, height=900) as page:
        page.wait_for_timeout(300)
        before = page.eval_on_selector_all("#staff-sidebar .sidebar__group", "els => els.map(e => e.dataset.sidebarGroup)")
        tb = page.locator('[data-sidebar-group="我要升學！"] .sidebar__group-title').bounding_box()
        fb = page.locator("#staff-sidebar .sidebar__group").first.bounding_box()
        page.mouse.move(tb["x"] + 20, tb["y"] + 10)
        page.mouse.down()
        page.wait_for_timeout(650)
        page.mouse.move(tb["x"] + 20, fb["y"] + 4, steps=12)
        page.mouse.up()
        moved = page.eval_on_selector_all("#staff-sidebar .sidebar__group", "els => els.map(e => e.dataset.sidebarGroup)")
        assert moved != before
        page.click("[data-sort-cancel]")
        after = page.eval_on_selector_all("#staff-sidebar .sidebar__group", "els => els.map(e => e.dataset.sidebarGroup)")
        assert after == before and not page.is_visible("[data-sort-bar]")


def test_rename_is_cleaned_and_shown(tmp_path):
    """11-29 使用者：側欄名稱可以自己改（例如「我要升學！」改成「目標校系」）；清空就恢復原名。"""
    data = nav_prefs.clean({"sidebar_labels": {"我要升學！": "  目標   校系 ", "/a": "x" * 50, "/nope": "亂寫", "備審資料": "  "}},
                           GROUPS, nav_prefs.BUBBLE_LABELS)
    assert data["sidebar_labels"] == {"我要升學！": "目標 校系", "/a": "x" * nav_prefs.NAME_MAX}
    assert nav_prefs.label(data, "我要升學！", "我要升學！") == "目標 校系"
    assert nav_prefs.label(data, "備審資料", "備審資料") == "備審資料"
    app = _app(tmp_path)
    client = login(app)
    assert _post(client, {"data": {"sidebar_labels": {"我要升學！": "目標校系<b>"}}}).get_json()["ok"]
    page = client.get("/student/dashboard").get_data(as_text=True)
    side = page.split('id="staff-sidebar"', 1)[1].split("</aside>", 1)[0]
    assert '<span class="sidebar__group-name">目標校系&lt;b&gt;</span>' in side  # 顯示新名字，而且不會變成 HTML
    assert 'data-sidebar-group="我要升學！"' in side  # 排序用的還是原本的名字


def test_teacher_can_sort_and_rename_too(tmp_path):
    """11-29 使用者：這項功能適用於全體使用者。老師沒有手機底部列、泡泡分頁；工作台不能收起來。"""
    app = _app(tmp_path)
    with app.app_context():
        t = User(username="teacher_syn", display_name="合成老師", role="teacher")
        t.set_password("pw")
        db.session.add(t)
        db.session.commit()
    client = login(app, "teacher_syn")
    page = client.get("/teacher/dashboard").get_data(as_text=True)
    assert "data-nav-sort" in page and "data-nav-edit-open" in page and 'id="nav-edit"' in page
    assert 'data-nav-edit-tab="bar"' not in page and 'data-nav-edit-tab="bubble"' not in page
    res = _post(client, {"data": {"sidebar_groups": ["班級照護"], "sidebar_hidden": ["/teacher/dashboard"],
                                  "sidebar_labels": {"班級照護": "我的班"}}})
    saved = res.get_json()["data"]
    assert saved["sidebar_groups"] == ["班級照護"] and saved["sidebar_hidden"] == []
    page = client.get("/teacher/dashboard").get_data(as_text=True)
    side = page.split('id="staff-sidebar"', 1)[1].split("</aside>", 1)[0]
    assert side.index('data-sidebar-group="班級照護"') < side.index('data-sidebar-group="開始"')
    assert '<span class="sidebar__group-name">我的班</span>' in side


def test_pencil_rename_and_enter_saves(browser, tmp_path):
    """12-02 走查第 28 項：平常看不到鉛筆、Tab 停不到；按「整理側欄」才出現 → 點了改名 → Enter 就存；Esc 放棄；小項目也能改。"""
    from tests.mobile_browser import open_page
    client = login(_app(tmp_path))
    with open_page(browser, client, "/student/dashboard", width=1280, height=900) as page:
        page.wait_for_timeout(300)

        def post(route):
            res = client.post("/nav-prefs", data=route.request.post_data, content_type="application/json")
            route.fulfill(status=res.status_code, body=res.get_data(), headers={"Content-Type": "application/json"})
        page.route("**/nav-prefs", post)
        title = page.locator('[data-sidebar-group="我要升學！"] .sidebar__group-title')
        pen = page.locator('[data-sidebar-group="我要升學！"] > .sidebar__rename-btn')
        assert pen.evaluate("e => getComputedStyle(e).display") == "none"  # 平常看不到、Tab 也停不到
        title.hover()
        assert pen.evaluate("e => getComputedStyle(e).display") == "none"  # 滑過也不出現
        page.click("[data-nav-tidy]")
        assert page.get_attribute("[data-nav-tidy]", "aria-pressed") == "true"
        assert pen.is_visible()
        assert pen.evaluate("e => e.getBoundingClientRect().width") >= 44  # 觸控目標至少 44px
        pen.click()
        box = page.locator(".sidebar__rename")
        assert box.is_visible() and box.input_value() == "我要升學！"
        box.fill("先不要")
        box.press("Escape")
        assert title.inner_text().strip() == "我要升學！" and not page.is_visible("[data-sort-bar]")
        assert title.get_attribute("aria-expanded") == "true"  # 點鉛筆不會收合大類
        title.dblclick()  # 電腦連點兩下也還可以
        page.locator(".sidebar__rename").fill("目標校系")
        page.locator(".sidebar__rename").press("Enter")
        page.wait_for_timeout(500)
        assert page.inner_text(".sb-sort-toast.is-on") == "已儲存"
        assert title.get_attribute("aria-expanded") == "true"
        page.reload()
        page.wait_for_timeout(300)
        assert page.inner_text('[data-sidebar-group="我要升學！"] .sidebar__group-name') == "目標校系"
        page.click("[data-nav-tidy]")
        # 改完點別處（小項目）：出現儲存列，按儲存才存
        # 小項目也能改：滑過「插大」點鉛筆
        page.locator('#staff-sidebar a[href="/student/targets?track=transfer"]').hover()
        page.locator('#staff-sidebar li:has(> a[href="/student/targets?track=transfer"]) > .sidebar__rename-btn').click()
        page.locator(".sidebar__rename").fill("升學")
        page.locator("main").click(position={"x": 5, "y": 5})
        assert page.inner_text("[data-sort-msg]") == "名稱有變更"
        assert page.inner_text('#staff-sidebar a[href="/student/targets?track=transfer"] .sidebar__text') == "升學"
        page.click("[data-sort-cancel]")
        assert page.inner_text('#staff-sidebar a[href="/student/targets?track=transfer"] .sidebar__text') == "插大"


def test_collapse_and_fold_all_really_hide_items(browser, tmp_path):
    """11-29 使用者回報「全部展開／收合不能用」：鉛筆鈕插在標題和清單中間，收合規則（標題 + 清單）失效，
    箭頭有變、項目卻沒藏起來。這裡檢查項目真的看不到／看得到，不只看 aria-expanded。電腦、手機都測。"""
    from tests.mobile_browser import open_page
    client = login(_app(tmp_path))
    for width in (1280, 375):
        with open_page(browser, client, "/student/dashboard", width=width, height=900) as page:
            page.wait_for_timeout(300)
            if width < 900:
                page.click(".topbar__menu")
                page.wait_for_timeout(400)
            group = '[data-sidebar-group="我要升學！"]'
            items = page.locator(f"{group} .sidebar__items")
            assert items.is_visible()
            page.click(f"{group} .sidebar__group-title")
            page.wait_for_timeout(300)
            assert not items.is_visible(), width  # 點標題收起來，項目真的不見
            page.click("[data-groups-toggle]")  # 有收起來的 → 全部展開
            page.wait_for_timeout(300)
            assert items.is_visible(), width
            page.click("[data-groups-toggle]")  # 全部收合
            page.wait_for_timeout(300)
            visible = page.eval_on_selector_all("#staff-sidebar .sidebar__items", "els => els.filter(e => e.getBoundingClientRect().height > 0).length")
            assert visible == 0, (width, visible)


def test_prefs_are_kept_per_identity(tmp_path):
    """合併身分組後，同一個帳號切換老師／科助身分，各自的排法分開存，存一邊不會蓋掉另一邊；恢復預設也只動目前身分。"""
    app = _app(tmp_path)
    with app.app_context():
        u = User(username="dual_syn", display_name="合成雙身分", role="teacher")
        u.set_password("pw")
        db.session.add(u)
        db.session.commit()
        teacher_groups = [("開始", "home", [("工作台", "/teacher/dashboard", "home")]), ("班級照護", "people", [("學生名單", "/t1", "list"), ("目標校系", "/t2", "target")])]
        staff_groups = [("開始", "home", [("工作台", "/staff/dashboard", "home")]), ("學生資料", "people", [("轉學生", "/s1", "swap"), ("轉科", "/s2", "swap")])]
        nav_prefs.save(u, {"sidebar_groups": ["班級照護"], "sidebar_labels": {"班級照護": "我的班"}}, teacher_groups, ())
        u.role, u.job_title = "staff", "科助"
        assert nav_prefs.load(u) == {}  # 科助身分還沒排過
        nav_prefs.save(u, {"sidebar_groups": ["學生資料"]}, staff_groups, ())
        u.role, u.job_title = "teacher", None
        assert nav_prefs.load(u)["sidebar_labels"] == {"班級照護": "我的班"}  # 老師身分的沒被蓋掉
        nav_prefs.reset(u)
        assert nav_prefs.load(u) == {}
        u.role, u.job_title = "staff", "科助"
        assert nav_prefs.load(u)["sidebar_groups"] == ["學生資料"]  # 恢復預設只動老師身分


def test_old_unscoped_prefs_still_load(tmp_path):
    """今天稍早存的舊格式（沒分身分）照樣讀得到；下次儲存就換成新格式。"""
    app = _app(tmp_path)
    with app.app_context():
        user = User.query.filter_by(username="student_syn").one()
        db.session.add(UserNavPreference(user_id=user.id, data=json.dumps({"sidebar_groups": ["備審資料"]})))
        db.session.commit()
        assert nav_prefs.load(user)["sidebar_groups"] == ["備審資料"]
        nav_prefs.save(user, {"sidebar_groups": ["我要升學！"]}, GROUPS, nav_prefs.BUBBLE_LABELS)
        stored = json.loads(UserNavPreference.query.filter_by(user_id=user.id).one().data)
        assert list(stored) == ["by_identity"] and stored["by_identity"]["student"]["sidebar_groups"] == ["我要升學！"]
