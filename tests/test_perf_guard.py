"""自動降低特效與效能修正（2026-11-25，W10，合成資料）。

行為（降級判斷、開關、減少動態）由 scripts/perf_guard_check.py 用 Edge 實測；這裡只檢查靜態約定，避免被改壞：
- 每一頁（含登入頁）都載入 perf-lite.css 與 perf-guard.js，且 perf-guard.js 先於 student-v2.js；
- 教職員帳號選單有「特效」三段開關；
- 背景方塊的動畫影格裡沒有 var()（含 var() 的影格每格都要重算樣式）；
- 實習履歷捲動時不重複寫入屬性（resume-editor.js、typing-mode.js）。
"""
import re
from pathlib import Path

import pytest

from app import create_app
from app.extensions import db
from app.models import User

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "app" / "static"


@pytest.fixture()
def client(tmp_path):
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True, "UPLOAD_FOLDER": str(tmp_path)})
    with app.app_context():
        db.create_all()
        for username, role in (("student_syn", "student"), ("teacher_syn", "teacher")):
            user = User(username=username, display_name="合成帳號", role=role)
            user.set_password("pw")
            db.session.add(user)
        db.session.commit()
    return app.test_client()


def _login(client, username):
    return client.post("/login" if username.startswith("student") else "/staff/login",
                       data={"username": username, "password": "pw"}, follow_redirects=True)


def test_every_page_loads_perf_assets_before_student_v2(client):
    html = _login(client, "student_syn").get_data(as_text=True)
    assert "css/perf-lite.css" in html
    assert html.index("js/perf-guard.js") < html.index("js/student-v2.js")
    assert "css/perf-lite.css" in client.get("/login").get_data(as_text=True)


def test_staff_account_menu_has_three_way_effects_switch(client):
    # 2026-11-25：教職員改用學生端同一組設定（js/student-v2.js 插入「特效」三段：自動／全開／精簡），伺服器不再另畫一組
    html = _login(client, "teacher_syn").get_data(as_text=True)
    assert "data-perf-set=" not in html and 'id="account-menu-panel"' in html and "js/student-v2.js" in html
    js = (STATIC / "js" / "student-v2.js").read_text(encoding="utf-8")
    assert 'segHtml("ui-perf", [["auto"' in js and '["full", "全開"' in js and '["lite", "精簡' in js


def test_bg_squares_keyframes_have_no_var():
    css = (STATIC / "css" / "bg-squares.css").read_text(encoding="utf-8")
    for name in ("bg-square-rise", "bg-square-rise-panel"):
        body = re.search(r"@keyframes " + name + r" \{(.*?)\n\}", css, re.S).group(1)
        assert "var(" not in body


def test_scroll_handlers_skip_redundant_writes():
    resume = (STATIC / "js" / "resume-editor.js").read_text(encoding="utf-8")
    assert "key === appliedKey" in resume
    typing = (STATIC / "js" / "typing-mode.js").read_text(encoding="utf-8")
    assert 'classList.contains("is-reading")' in typing


def test_lite_mode_keeps_layout_and_only_removes_effects():
    css = (STATIC / "css" / "perf-lite.css").read_text(encoding="utf-8")
    assert 'html[data-perf="lite"]' in css and "prefers-reduced-motion" in css
    # 精簡模式只能動 animation／transition／backdrop-filter，不得改版面屬性
    for forbidden in ("display: none", "width:", "height:", "margin", "padding: 0", "font-size"):
        assert forbidden not in css.split("自動降級後的一次性提示")[0]


def test_lite_mode_never_stops_background_squares():
    # 使用者 2026-11-25：背景方塊要一直是原本「往上飄、邊飄邊轉」的動畫，精簡模式不得把它停成靜止的正方形
    css = re.sub(r"/\*.*?\*/", "", (STATIC / "css" / "perf-lite.css").read_text(encoding="utf-8"), flags=re.S)
    rules = re.findall(r"([^{}]+)\{([^{}]*)\}", css)
    for selector, body in rules:
        if "bg-squares" in selector and 'data-perf="lite"' in selector:
            assert "animation" not in body, selector
