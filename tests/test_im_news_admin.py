"""管理員「資管科最新活動 Agent」頁：排程、立即更新、隱藏單則（2026-11-30 使用者）。

測試一律用假網頁，不連官網；標題是假標題，僅為測試資料。
"""
from datetime import datetime, timedelta, timezone

import pytest

from app import create_app
from app.extensions import db
from app.models import AuditLog, User
from app.services import im_news

NOW = datetime(2026, 11, 30, 9, 0, tzinfo=timezone.utc)


def _page(titles, start_id=50000, rcg=16):
    rows = "".join(
        f'<div class="mtitle"><a href="https://im.ukn.edu.tw/p/406-1028-{start_id - i},r{rcg}.php?Lang=zh-tw">{t}</a></div>'
        for i, t in enumerate(titles))
    return f"<html><body>{rows}</body></html>".encode("utf-8")


def _fetch(url):
    if "-16-1." in url:
        return _page(["115學年度專題初審結果", "114學年度實習生返校座談會"])
    return _page([])


@pytest.fixture()
def app(tmp_path):
    app = create_app({"TESTING": True, "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
                      "WTF_CSRF_ENABLED": False, "INSTANCE_DIR_OVERRIDE": str(tmp_path)})
    app.instance_path = str(tmp_path)
    with app.app_context():
        db.create_all()
        for name, role in (("news-admin", "admin"), ("news-student", "student")):
            user = User(username=name, display_name=name, role=role)
            user.set_password("test-password")
            db.session.add(user)
        db.session.commit()
        yield app
        db.session.remove()
        db.drop_all()


def _login(app, username):
    client = app.test_client()
    client.post("/login", data={"username": username, "password": "test-password"})
    return client


def test_schedule_default_daily_and_runs_only_when_due(app):
    calls = []
    run = lambda: calls.append(1) or True  # noqa: E731
    assert im_news.schedule_status()["label"] == "每天"
    assert im_news.run_if_due(NOW, runner=run) == "ran" and calls == [1]  # 從沒抓過：馬上抓
    assert im_news.run_if_due(NOW + timedelta(hours=5), runner=run) == "not_due"
    assert im_news.run_if_due(NOW + timedelta(hours=25), runner=run) == "ran" and calls == [1, 1]


def test_interval_can_be_weekly_or_off(app):
    admin = User.query.filter_by(role="admin").one()
    im_news.set_interval(168, admin)
    assert im_news.schedule_status()["label"] == "每週"
    im_news.set_interval(0, admin)
    assert im_news.run_if_due(NOW, runner=lambda: True) == "off"
    assert im_news.schedule_status()["next"] is None
    with pytest.raises(ValueError):
        im_news.set_interval(5, admin)


def test_refresh_records_success_and_failure(app):
    assert im_news.refresh(fetcher=_fetch, pause=0) is True
    status = im_news.last_attempt()
    assert status["ok"] is True and status["count"] == 2 and status["at"]

    def broken(url):
        raise OSError("連不上")

    assert im_news.refresh(fetcher=broken, pause=0) is False
    status = im_news.last_attempt()
    assert status["ok"] is False and "沒有抓到" in status["error"]
    # 失敗時首頁沿用上一次的內容
    assert im_news.home_data(background=False)["categories"][0]["count"] == 1


def test_hidden_item_disappears_from_homepage(app):
    im_news.refresh(fetcher=_fetch, pause=0)
    admin = User.query.filter_by(role="admin").one()
    im_news.set_hidden(50000, True, admin)
    page = app.test_client().get("/").get_data(as_text=True)
    assert "115學年度專題初審結果" not in page
    assert "114學年度實習生返校座談會" in page
    im_news.set_hidden(50000, False, admin)
    assert "115學年度專題初審結果" in app.test_client().get("/").get_data(as_text=True)


def test_admin_page_shows_status_and_actions(app):
    im_news.refresh(fetcher=_fetch, pause=0)
    client = _login(app, "news-admin")
    page = client.get("/admin/im-news").get_data(as_text=True)
    assert "資管科最新活動 Agent" in page
    assert "立即更新" in page and "每天" in page and "每週" in page
    assert "115學年度專題初審結果" in page and "2 則" in page
    # 選單「AI 與 Agent」裡有這一頁
    assert 'href="/admin/im-news"' in client.get("/admin/agent").get_data(as_text=True)


def test_admin_actions_change_settings_and_leave_audit(app, monkeypatch):
    monkeypatch.setattr(im_news, "_school_fetch", _fetch)
    client = _login(app, "news-admin")
    assert client.post("/admin/im-news/refresh").status_code == 302
    assert im_news.last_attempt()["ok"] is True
    client.post("/admin/im-news/interval", data={"hours": "168"})
    assert im_news.schedule_status()["label"] == "每週"
    client.post("/admin/im-news/50000/hide", data={"hidden": "1"})
    assert 50000 in im_news.hidden_ids()
    actions = {row.action for row in AuditLog.query.all()}
    assert {"im_news.refresh", "im_news.interval", "im_news.hide"} <= actions


def test_student_cannot_open_admin_page(app):
    client = _login(app, "news-student")
    assert client.get("/admin/im-news").status_code in (302, 403)
    assert client.post("/admin/im-news/refresh").status_code in (302, 403)
    assert im_news.last_attempt() is None
