"""升學 Agent 定期自動巡查（2026-11-27 使用者：每半年抓各校最新招生資訊）。（僅為測試資料）"""
from datetime import datetime, timedelta, timezone

import pytest

from app import create_app
from app.extensions import db
from app.models import User
from app.services import agent_scheduler as scheduler

NOW = datetime(2026, 11, 27, 9, 0, tzinfo=timezone.utc)


@pytest.fixture()
def app():
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True})
    with app.app_context():
        db.create_all()
        admin = User(username="adm", display_name="管理員", role="admin")
        admin.set_password("pw")
        db.session.add(admin)
        db.session.commit()
        yield app


def test_first_start_only_starts_the_clock_then_runs_every_half_year(app):
    calls = []
    run = lambda: calls.append(1)  # noqa: E731
    assert scheduler.run_if_due(NOW, runner=run) == "started" and calls == []
    assert scheduler.run_if_due(NOW + timedelta(days=100), runner=run) == "not_due" and calls == []
    assert scheduler.run_if_due(NOW + timedelta(days=183), runner=run) == "ran" and calls == [1]
    assert scheduler.run_if_due(NOW + timedelta(days=184), runner=run) == "not_due" and calls == [1]
    status = scheduler.status(NOW + timedelta(days=184))
    assert status["label"] == "每半年" and status["next"].date() == (NOW + timedelta(days=183 + 182)).date()


def test_interval_can_be_changed_or_turned_off(app):
    admin = User.query.one()
    scheduler.set_interval(91, admin)
    assert scheduler.status()["label"] == "每季"
    scheduler.set_interval(0, admin)
    assert scheduler.run_if_due(NOW, runner=lambda: None) == "off" and scheduler.status()["next"] is None
    with pytest.raises(ValueError):
        scheduler.set_interval(7, admin)


def test_scheduler_thread_is_not_started_in_tests(app):
    assert scheduler.start(app) is None


def test_admin_sees_and_changes_auto_patrol_on_agent_page(app):
    client = app.test_client()
    client.post("/admin/login", data={"username": "adm", "password": "pw"})
    page = client.get("/admin/agent").get_data(as_text=True)
    assert "定期自動巡查：每半年" in page and 'name="days"' in page
    response = client.post("/admin/agent/auto-patrol", data={"days": "365"})
    assert response.status_code == 302
    assert "定期自動巡查：每年" in client.get("/admin/agent").get_data(as_text=True)


# ---------- 2026-12-27：可以查勤一點；查到有變才通知 ----------

def test_daily_and_monthly_can_be_chosen(app):
    admin = User.query.one()
    for days, label in ((1, "每天"), (30, "每 30 天")):
        scheduler.set_interval(days, admin)
        assert scheduler.status()["label"] == label
    assert scheduler.run_if_due(NOW, runner=lambda: None) == "started"
    assert scheduler.run_if_due(NOW + timedelta(days=29), runner=lambda: None) == "not_due"
    assert scheduler.run_if_due(NOW + timedelta(days=30), runner=lambda: None, count=lambda: 0) == "ran"


def test_admin_is_told_only_when_something_changed(app):
    from app.models import Notification
    scheduler.set_interval(1, User.query.one())
    scheduler.run_if_due(NOW, runner=lambda: None)
    assert scheduler.run_if_due(NOW + timedelta(days=1), runner=lambda: None, count=lambda: 5) == "ran"
    assert Notification.query.count() == 0      # 沒變：不吵
    numbers = iter([5, 8])
    assert scheduler.run_if_due(NOW + timedelta(days=2), runner=lambda: None, count=lambda: next(numbers)) == "ran"
    note = Notification.query.one()
    assert "3 處更新" in note.message and note.link == "/admin/agent" and note.recipient_id == User.query.one().id
    scheduler.notify_admins(2, NOW + timedelta(days=2))     # 同一天不重複通知
    assert Notification.query.count() == 1


def test_real_change_counter_reads_the_table(app):
    assert scheduler._changes() == 0


def test_interval_can_be_set_from_the_org_page(app):
    client = app.test_client()
    client.post("/admin/login", data={"username": "adm", "password": "pw"})
    page = client.get("/admin/agent/org").get_data(as_text=True)
    assert "定期自動查" in page and "現在：每半年" in page and "沒變不會吵你" in page
    response = client.post("/admin/agent/auto-patrol", data={"days": "30", "back": "org"})
    assert response.status_code == 302 and "/admin/agent/org" in response.headers["Location"]
    assert "現在：每 30 天" in client.get("/admin/agent/org").get_data(as_text=True)
    bad = client.post("/admin/agent/auto-patrol", data={"days": "7", "back": "org"})
    assert "/admin/agent/org" in bad.headers["Location"] and "error=" in bad.headers["Location"]
