"""備審時間線行事曆訂閱（.ics）。（僅為測試資料）"""
from datetime import datetime
from urllib.parse import parse_qs, urlsplit


def test_single_google_event_preserves_two_all_day_dates():
    from app.services.calendar_feed import google_event_url

    url = urlsplit(google_event_url({
        "name": "軟體應用乙級證照",
        "start": datetime(2026, 11, 25),
        "end": datetime(2026, 11, 26),
        "all_day": True,
        "uid": "local-only",
    }))
    assert url.netloc == "calendar.google.com"
    assert parse_qs(url.query) == {
        "action": ["TEMPLATE"],
        "text": ["軟體應用乙級證照"],
        "dates": ["20261125/20261127"],
        "ctz": ["Asia/Taipei"],
    }

import pytest

from app import create_app
from app.extensions import db
from app.models import AuditLog, StudentProfile, SystemSetting, User
from app.services import calendar_feed, check_dates


@pytest.fixture()
def app(request):
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True,
                      "WTF_CSRF_ENABLED": False, "TWO_FACTOR_REQUIRED": False,
                      "TRUST_PROXY": getattr(request, "param", False)})
    with app.app_context():
        db.create_all()
        yield app


def make_student(username="cal1"):
    user = User(username=username, display_name="合成學生", role="student")
    user.set_password("pw-123456789")
    db.session.add(user)
    db.session.flush()
    db.session.add(StudentProfile(user_id=user.id, student_no=username, class_name="資五甲", admission_year=111))
    db.session.commit()
    return user


def test_build_ics_is_valid_and_has_events(app):
    student = make_student()
    events = [
        {"uid": "a", "name": "報名,截止;測試", "start": datetime(2026, 3, 2, 9, 0), "end": None,
         "all_day": False, "description": "", "url": "https://example.edu.tw"},
        {"uid": "b", "name": "畢業檢核", "start": datetime(2026, 5, 1), "end": None, "all_day": True,
         "description": "很長的說明" * 30, "url": ""},
    ]
    text = calendar_feed.build_ics(student, events)
    assert text.startswith("BEGIN:VCALENDAR\r\n") and text.endswith("END:VCALENDAR\r\n")
    assert "DTSTART:20260302T010000Z" in text  # 台灣 09:00 = UTC 01:00
    assert "DTSTART;VALUE=DATE:20260501" in text and "DTEND;VALUE=DATE:20260502" in text
    assert "SUMMARY:報名\\,截止\\;測試" in text
    assert all(len(line.encode("utf-8")) <= 75 for line in text.split("\r\n"))


def test_collect_includes_skill_review_and_check_dates(app):
    student = make_student()
    db.session.add(SystemSetting(key=check_dates.FIRST_KEY, value="2026-05-01"))
    db.session.commit()
    names = [e["name"] for e in calendar_feed.collect_events(student)]
    assert any(n.startswith("二技技優甄審：") for n in names)
    assert any(n.startswith("畢業檢核：") for n in names)


def login(client, username):
    client.post("/login", data={"username": username, "password": "pw-123456789"})


def test_google_export_requires_matching_state_and_imports_current_events(app, monkeypatch):
    from urllib.parse import parse_qs, urlsplit
    from app.services import google_calendar_export as export

    student = make_student()
    app.config.update(GOOGLE_OAUTH_CLIENT_ID="fake-id", GOOGLE_OAUTH_CLIENT_SECRET="fake-secret",
                      GOOGLE_CALENDAR_REDIRECT_URI="http://127.0.0.1/student/calendar/google/callback")
    client = app.test_client()
    login(client, "cal1")
    sent = []
    monkeypatch.setattr(export, "exchange_code", lambda config, code: "fake-token")
    monkeypatch.setattr(export, "sync_events",
                        lambda token, student_id, events: (sent.append((token, student_id, events)) or (len(events), 0)))
    start = "/student/calendar/google"
    callback = start + "/callback"
    assert client.get("/student/calendar/download").mimetype == "text/calendar"
    assert b"/student/calendar/download" in client.get("/student/schedule").data
    params = parse_qs(urlsplit(client.post(start).location).query)
    assert params["prompt"] == ["select_account"]
    client.get(callback, query_string={"state": "wrong", "code": "fake-code"})
    assert not sent
    state = parse_qs(urlsplit(client.post(start).location).query)["state"][0]
    client.get(callback, query_string={"state": state, "code": "fake-code"})
    assert len(sent) == 1 and sent[0][:2] == ("fake-token", student.id) and sent[0][2]
    client.get(callback, query_string={"state": state, "code": "fake-code"})
    assert len(sent) == 1


def test_google_export_uses_stable_ids_and_taipei_dates(monkeypatch):
    from app.services import google_calendar_export as export

    events = [
        {"uid": "timed", "name": "測試報名", "start": datetime(2026, 3, 2, 9),
         "end": None, "all_day": False, "description": "", "url": ""},
        {"uid": "day", "name": "測試檢核", "start": datetime(2026, 5, 1),
         "end": None, "all_day": True, "description": "", "url": ""},
    ]
    payloads = []

    def fake_post(url, headers, json, timeout):
        from requests import Response

        assert url == export.EVENTS_URL and headers == {"Authorization": "Bearer fake-token"}
        response = Response()
        response.status_code = 409 if any(payload["id"] == json["id"] for payload in payloads) else 200
        payloads.append(json)
        return response

    def fake_patch(url, headers, json, timeout):
        from requests import Response

        assert url.startswith(export.EVENTS_URL + "/") and headers == {"Authorization": "Bearer fake-token"}
        response = Response()
        response.status_code = 200
        return response

    monkeypatch.setattr(export.requests, "post", fake_post)
    monkeypatch.setattr(export.requests, "patch", fake_patch)
    assert export.sync_events("fake-token", 1, events) == (2, 0)
    assert export.sync_events("fake-token", 1, events) == (0, 2)
    assert payloads[0]["start"] == {"dateTime": "2026-03-02T09:00:00+08:00"}
    assert payloads[1]["end"] == {"date": "2026-05-02"}


def test_schedule_page_shows_private_url_and_feed_works_without_login(app):
    student = make_student()
    client = app.test_client()
    login(client, "cal1")
    page = client.get("/student/schedule").get_data(as_text=True)
    token = db.session.get(User, student.id).calendar_token
    assert token and f"/calendar/{token}.ics" in page
    resp = app.test_client().get(f"/calendar/{token}.ics")
    assert resp.status_code == 200 and resp.mimetype == "text/calendar"
    assert b"BEGIN:VCALENDAR" in resp.data
    assert app.test_client().get("/calendar/wrong-token.ics").status_code == 404


def test_reset_invalidates_old_url(app):
    student = make_student()
    client = app.test_client()
    login(client, "cal1")
    client.get("/student/schedule")
    old = db.session.get(User, student.id).calendar_token
    client.post("/student/calendar/reset")
    db.session.expire_all()
    new = db.session.get(User, student.id).calendar_token
    assert new and new != old
    assert app.test_client().get(f"/calendar/{old}.ics").status_code == 404
    assert app.test_client().get(f"/calendar/{new}.ics").status_code == 200
    assert AuditLog.query.filter_by(action="calendar.reset").count() == 1


def test_inactive_student_feed_is_gone(app):
    student = make_student()
    token = calendar_feed.commit_token(student)
    student.is_active = False
    db.session.commit()
    assert app.test_client().get(f"/calendar/{token}.ics").status_code == 404


@pytest.mark.parametrize("app", [False, True], indirect=True)
def test_subscription_address_uses_forwarded_origin_only_when_enabled(app):
    student = make_student()
    client = app.test_client()
    login(client, student.username)
    response = client.get("/student/schedule", headers={
        "X-Forwarded-Proto": "https",
        "X-Forwarded-Host": "calendar.example.test",
    })
    page = response.get_data(as_text=True)
    token = db.session.get(User, student.id).calendar_token
    origin = "https://calendar.example.test" if app.config["TRUST_PROXY"] else "http://localhost"
    assert f'value="{origin}/calendar/{token}.ics"' in page
    assert 'id="calendar-subscription-url"' in page and "readonly" in page
    assert "透過網址新增" in page and "下載 ICS 檔案" in page
    assert token not in str(response.headers)
    assert response.cache_control.private and response.cache_control.no_store

    anonymous = app.test_client()
    assert token.encode() not in anonymous.get("/student/schedule", follow_redirects=True).data
    other_student = make_student("cal2")
    login(anonymous, other_student.username)
    assert token.encode() not in anonymous.get("/student/schedule").data


def test_invalid_subscription_has_private_error_response(app):
    response = app.test_client().get("/calendar/invalid-test-token.ics")
    assert response.status_code == 404
    assert response.cache_control.no_store
    assert response.headers["Referrer-Policy"] == "no-referrer"
    assert b"invalid-test-token" not in response.data


def test_demo_access_log_masks_calendar_token(monkeypatch):
    from scripts.run_demo import DemoRequestHandler

    messages = []
    handler = object.__new__(DemoRequestHandler)
    handler.path = "/calendar/synthetic-private-token.ics"
    handler.command = "GET"
    handler.request_version = "HTTP/1.1"
    monkeypatch.setattr(handler, "log", lambda level, message, *args: messages.append(message % args))
    handler.log_request(200)
    assert "/calendar/" in messages[0]
    assert "synthetic-private-token" not in messages[0]
