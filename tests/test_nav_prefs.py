"""鉛筆功能（2026-11-29）：學生自己排側欄、手機底部列、「我的檔案」泡泡，排法存資料庫。資料僅為測試資料。"""
import json
import re

from app.extensions import db
from app.models import SystemSetting, User, UserNavPreference
from app.services import nav_prefs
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
    return client.post("/student/nav-prefs", data=json.dumps(body), content_type="application/json",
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
        assert json.loads(row.data)["sidebar_groups"] == ["備審資料"]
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
    res = client.post("/student/nav-prefs", data="{}", content_type="application/json")
    assert res.status_code == 400
    assert _post(client, {"action": "reset"}).status_code == 200
