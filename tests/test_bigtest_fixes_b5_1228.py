"""12-28 大測試修正（B5 組）：F-03 科助被主任關掉的功能寫「找主任」、F-21 已發布公告可唯讀打開、
E-09 學生手機底部列字級與對比、A-11 AI 費用頁的白話與新臺幣換算。僅為測試資料（合成）。"""
import re
from pathlib import Path

import pytest

from app.extensions import db
from app.models import Announcement, User
from app.services import announcement_service, assistant_permissions as perms

ROOT = Path(__file__).resolve().parents[1]


# ---------- F-03 ----------
@pytest.fixture
def setup():
    from tests.test_assistant_permissions import setup as _setup
    return _setup.__wrapped__()


def _login(app, username):
    from tests.test_assistant_permissions import login
    return login(app, username)


def _turn_off(app, *keys):
    from tests.test_assistant_permissions import turn_off
    turn_off(app, *keys)


@pytest.mark.parametrize("key,url", [("meeting_view", "/staff/meeting"), ("grade_overview", "/grade-overview"),
                                     ("student_view", "/staff/students")])
def test_assistant_403_says_ask_chief_when_switch_is_off(setup, key, url):
    _turn_off(setup, key)
    response = _login(setup, "assist").get(url)
    html = response.get_data(as_text=True)
    assert response.status_code == 403
    assert perms.DENIED_TEXT in html and "請洽系統管理員" not in html


def test_assistant_403_json_also_carries_the_reason(setup):
    _turn_off(setup, "meeting_view")
    response = _login(setup, "assist").get("/staff/meeting", headers={"Accept": "application/json"})
    assert response.status_code == 403 and response.get_json()["message"] == perms.DENIED_TEXT


def test_other_403_keeps_the_general_text(setup):
    """不是開關造成的 403（其他行政人員本來就不能看、導師開科辦頁）照舊顯示通用說明，不寫「主任沒有開給你」。"""
    html = _login(setup, "other_staff").get("/staff/meeting").get_data(as_text=True)
    assert perms.DENIED_TEXT not in html and "請洽系統管理員" in html
    _turn_off(setup, "meeting_view")
    response = _login(setup, "t1").get("/staff/meeting")
    assert response.status_code == 403 and perms.DENIED_TEXT not in response.get_data(as_text=True)
    assert _login(setup, "chief").get("/staff/meeting").status_code == 200   # 主任不受開關影響


# ---------- F-21 ----------
@pytest.fixture
def ann_app():
    from tests.test_dept_announcements import app as _app
    yield from _app.__wrapped__()


def _ann_login(app, name):
    from tests.test_dept_announcements import login
    return login(app, name)


def _publish(client):
    from tests.test_dept_announcements import create_and_publish
    return create_and_publish(client, title="測試公告（僅為測試資料）", body="全文第一行\n全文第二行")


@pytest.mark.parametrize("name", ["chf1", "ast1"])
def test_published_and_withdrawn_announcement_open_read_only(ann_app, name):
    client = _ann_login(ann_app, name)
    row = _publish(client)
    listing = client.get("/staff/announcements").get_data(as_text=True)
    assert f'href="/staff/announcements/{row.id}/edit" data-view-announcement' in listing
    for status in ("已發布", "已下架"):
        if status == "已下架":
            announcement_service.withdraw(db.session.get(Announcement, row.id), User.query.filter_by(username=name).one())
        response = client.get(f"/staff/announcements/{row.id}/edit")
        html = response.get_data(as_text=True)
        assert response.status_code == 200
        assert f"公告內容（{status}）" in html and "data-readonly-note" in html
        assert "全文第二行" in html and "對象：學生、老師" in html
        assert 'value="publish"' not in html and 'value="save"' not in html   # 唯讀：沒有發布、存草稿按鈕
        assert re.search(r'<textarea name="body"[^>]* readonly', html)
    assert 'data-view-announcement' in client.get("/staff/announcements").get_data(as_text=True)


def test_published_announcement_still_cannot_be_changed(ann_app):
    client = _ann_login(ann_app, "chf1")
    row = _publish(client)
    response = client.post(f"/staff/announcements/{row.id}/edit",
                           data={"title": "偷改", "body": "偷改", "audience": ["student"], "action": "publish"})
    # 12-28 F-22：錯誤訊息不再放網址（改成顯示一次的訊息），所以改成看跳回清單後畫面上有這句
    assert response.status_code == 302 and response.headers["Location"].endswith("/staff/announcements")
    assert "已發布或已下架的公告不能再修改" in client.get("/staff/announcements").get_data(as_text=True)
    assert db.session.get(Announcement, row.id).title == "測試公告（僅為測試資料）"


def test_draft_edit_page_is_not_read_only(ann_app):
    client = _ann_login(ann_app, "chf1")
    client.post("/staff/announcements/new", data={"title": "草稿（僅為測試資料）", "body": "內容", "audience": ["student"]})
    row = Announcement.query.order_by(Announcement.id.desc()).first()
    html = client.get(f"/staff/announcements/{row.id}/edit").get_data(as_text=True)
    assert "編輯公告草稿" in html and "data-readonly-note" not in html and 'value="publish"' in html
    assert "data-view-announcement" not in client.get("/staff/announcements").get_data(as_text=True)


# ---------- E-09 ----------
def test_student_tabbar_text_is_readable():
    css = (ROOT / "app/static/css/layout-v3/student-sidebar.css").read_text(encoding="utf-8")
    size = float(re.search(r"\.v3-tab__text \{ display: block; font-size: ([\d.]+)px", css).group(1))
    assert size >= 12
    alpha = int(re.search(r'html\[data-layout="v3"\] \.v3-tab \{ color: color-mix\(in srgb, var\(--ink, #2b2622\) (\d+)%', css).group(1))
    assert alpha >= 75


# ---------- A-11 ----------
def test_ai_cost_explains_token_and_shows_twd():
    import tests.test_admin_ai_runs_stats as stats
    import tempfile
    with tempfile.TemporaryDirectory(dir=str(ROOT.parent.parent / "cache" / "temp")) as folder:
        app = stats.app.__wrapped__(Path(folder))
        stats.seed(app)
        html = stats.login(app, "adm").get("/admin/ai-runs").get_data(as_text=True)
    cost = re.search(r"data-cost.*?</section>", html, re.S).group(0)
    assert "token 是 AI 計費用的字數單位" in cost
    assert "約合新臺幣" in cost and "1 美元＝32 元" in cost
    usd = float(re.search(r'insight-head__num">約 ([\d.]+)<', cost).group(1))
    twd = float(re.search(r"data-cost-twd>([\d.]+)<", cost).group(1))
    assert twd == pytest.approx(usd * 32, abs=0.01)
