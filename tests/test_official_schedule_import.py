"""管理員「從官方日程表更新」：不用 AI 讀招聯會官方日程表，存成候選，核准後才換掉升學時程（11-26）。

測試資料是招聯會 115.11.18 公布的 116 學年度官方日程表（tests/fixtures/admission/116enterdate.pdf）。
"""
import csv
from datetime import datetime
from pathlib import Path

import pytest

from app import create_app
from app.extensions import db
from app.models import AdmissionScheduleEvent, AuditLog, User
from app.services import official_schedule_import as importer
from app.services.admission_schedule import SCHEDULE_FILE, load_schedule

PDF = (Path(__file__).parent / "fixtures" / "admission" / "116enterdate.pdf").read_bytes()


@pytest.fixture
def app():
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True, "WTF_CSRF_ENABLED": False})
    with app.app_context():
        db.create_all()
        admin = User(username="admin1", display_name="管理員", role="admin")
        admin.set_password("pw")
        db.session.add(admin)
        db.session.commit()
    return app


def test_parse_reads_all_13_items_same_as_hand_checked_file():
    events, missing = importer.parse(PDF, 116)
    assert missing == [] and len(events) == 13
    manual = {r["項目"]: (r["開始"], r["結束"], r["頁碼"]) for r in csv.DictReader(open(SCHEDULE_FILE, encoding="utf-8-sig"))
              if r["學年度"] == "116"}
    for event in events:
        got = (event["start"].strftime("%Y-%m-%d %H:%M"), event["end"].strftime("%Y-%m-%d %H:%M") if event["end"] else "",
               str(event["page"]))
        assert got == manual[event["name"]], event["name"]


def test_compatibility_characters_and_24_oclock_are_handled():
    events = {e["name"]: e for e in importer.parse(PDF, 116)[0]}
    # 原文「參」「讀」是相容字，正規化後才比對得到
    assert "各校公告指定項目甄審時間" in events and "登記就讀志願序" in events
    assert events["繳交報名費"]["end"] == datetime(2027, 4, 22, 23, 59)  # 「24：00止」


def admin_client(app):
    client = app.test_client()
    client.post("/admin/login", data={"username": "admin1", "password": "pw"})
    return client


def test_button_saves_candidates_only_until_admin_approves(app, monkeypatch):
    from app.services import admission_agent_service
    monkeypatch.setattr(admission_agent_service, "fetch_url", lambda url: (PDF, "application/pdf"))
    client = admin_client(app)
    assert "從官方日程表更新" in client.get("/admin/agent").get_data(as_text=True)
    response = client.post("/admin/agent/schedule/official-import", data={"year": "116"})
    assert response.status_code == 302 and "candidate-schedules" in response.location
    with app.app_context():
        candidates = AdmissionScheduleEvent.query.filter_by(admission_year=116, status="candidate").all()
        assert len(candidates) == 13 and all("#page=" in c.source_url for c in candidates)
        assert AuditLog.query.filter_by(action="admission_schedule.official_import").count() == 1
        before = load_schedule()[("skill_review", 116)]
        assert before == load_schedule(SCHEDULE_FILE)[("skill_review", 116)]  # 還沒核准，學生看到的不變
    client.post("/admin/agent/schedule/skill_review/116/approve")
    with app.app_context():
        published = load_schedule()[("skill_review", 116)]
        assert len(published) == 13 and all(e["page"] in (1, 2) for e in published)
        assert all(e["source"].endswith("116enterdate.pdf") for e in published)


def test_running_again_replaces_old_candidates_not_duplicate(app, monkeypatch):
    from app.services import admission_agent_service
    monkeypatch.setattr(admission_agent_service, "fetch_url", lambda url: (PDF, "application/pdf"))
    client = admin_client(app)
    client.post("/admin/agent/schedule/official-import", data={"year": "116"})
    client.post("/admin/agent/schedule/official-import", data={"year": "116"})
    with app.app_context():
        assert AdmissionScheduleEvent.query.filter_by(admission_year=116, status="candidate").count() == 13


def test_not_published_yet_or_bad_input_shows_error_and_saves_nothing(app, monkeypatch):
    from app.services import admission_agent_service

    def offline(url):
        raise OSError("HTTP Error 404")
    monkeypatch.setattr(admission_agent_service, "fetch_url", offline)
    client = admin_client(app)
    response = client.post("/admin/agent/schedule/official-import", data={"year": "117"})
    assert "error=" in response.location
    assert "error=" in client.post("/admin/agent/schedule/official-import", data={"year": "abc"}).location
    monkeypatch.setattr(admission_agent_service, "fetch_url", lambda url: (b"<html>not yet</html>", "text/html"))
    assert "error=" in client.post("/admin/agent/schedule/official-import", data={"year": "117"}).location
    with app.app_context():
        assert AdmissionScheduleEvent.query.count() == 0


def test_only_admin_can_import(app):
    with app.app_context():
        user = User(username="t9", display_name="老師", role="teacher")
        user.set_password("pw")
        db.session.add(user)
        db.session.commit()
    client = app.test_client()
    client.post("/staff/login", data={"username": "t9", "password": "pw"})
    assert client.post("/admin/agent/schedule/official-import", data={"year": "116"}).status_code in (302, 401, 403)
    with app.app_context():
        assert AdmissionScheduleEvent.query.count() == 0
