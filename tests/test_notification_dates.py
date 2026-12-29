"""滿 7 天的通知改寫日期（台灣時間）；電腦沒有時區資料也要開得起來。全部假資料，僅為測試資料。"""
import sys
from datetime import datetime, timedelta, timezone

from app.extensions import db
from app.models import Notification, User
from app.routes.graduation import _ago
from tests.test_admission_agent import admin, app  # noqa: F401  (app 是 fixture)


def test_old_notifications_open_without_time_zone_data(app, monkeypatch):
    monkeypatch.setitem(sys.modules, "zoneinfo", None)      # 等於電腦沒有時區資料
    admin(app)
    with app.app_context():
        user = User.query.filter_by(username="admin").one()
        old = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=9)
        db.session.add(Notification(recipient_id=user.id, message="九天前的通知", link="/notifications", created_at=old))
        db.session.commit()
    client = app.test_client()
    client.post("/login", data={"username": "admin", "password": "pw"})
    page = client.get("/notifications")
    assert page.status_code == 200 and "九天前的通知" in page.get_data(as_text=True)


def test_old_dates_are_shown_in_taiwan_time():
    assert _ago(datetime(2026, 1, 1, 17, 0)) == "2026-01-02"
    assert _ago(datetime.now(timezone.utc) - timedelta(days=6, hours=1)) == "6 天前"
