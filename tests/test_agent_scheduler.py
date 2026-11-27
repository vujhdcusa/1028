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
