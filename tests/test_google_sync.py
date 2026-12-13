"""Google 日曆：按一下同步整份月曆（新增或更新），手機只用按鈕。（僅為測試資料，Google 一律用假物件）"""
from datetime import datetime
from urllib.parse import parse_qs, urlsplit

import pytest
from requests import HTTPError, Response

from app import create_app
from app.extensions import db
from app.models import StudentProfile, SystemSetting, User
from app.services import check_dates
from app.services import google_calendar_export as export


def event(uid, name, start, end=None, all_day=False):
    return {"uid": uid, "name": name, "start": start, "end": end, "all_day": all_day, "description": "", "url": ""}


def fake_http(monkeypatch, post_codes=None, patch_code=200):
    calls = []

    def respond(code):
        response = Response()
        response.status_code = code
        return response

    def fake_post(url, headers, json, timeout):
        calls.append(("post", json))
        return respond((post_codes or {}).get(json["summary"], 200))

    def fake_patch(url, headers, json, timeout):
        calls.append(("patch", url, json))
        return respond(patch_code)

    monkeypatch.setattr(export.requests, "post", fake_post)
    monkeypatch.setattr(export.requests, "patch", fake_patch)
    return calls


def test_sync_adds_new_and_updates_existing(monkeypatch):
    calls = fake_http(monkeypatch, post_codes={"舊行程": 409})
    events = [event("a", "新行程", datetime(2026, 3, 2, 9)), event("b", "舊行程", datetime(2026, 5, 1), all_day=True)]
    assert export.sync_events("tok", 1, events) == (1, 1)
    assert [call[0] for call in calls] == ["post", "post", "patch"]
    patched_url, patched = calls[2][1], calls[2][2]
    assert patched_url.endswith("/" + patched["id"]) and patched["summary"] == "舊行程"


def test_sync_raises_when_update_fails(monkeypatch):
    fake_http(monkeypatch, post_codes={"舊行程": 409}, patch_code=500)
    with pytest.raises(HTTPError):
        export.sync_events("tok", 1, [event("b", "舊行程", datetime(2026, 5, 1), all_day=True)])


def test_multi_day_all_day_event_keeps_every_day():
    payload = export.event_payload(1, event("m", "校外參訪", datetime(2026, 12, 10), datetime(2026, 12, 13), all_day=True))
    assert payload["start"] == {"date": "2026-12-10"} and payload["end"] == {"date": "2026-12-13"}
    single = export.event_payload(1, event("s", "單日", datetime(2026, 12, 10), None, all_day=True))
    assert single["end"] == {"date": "2026-12-11"}


def test_configured_depends_only_on_credentials_not_demo_mode():
    full = {"GOOGLE_OAUTH_CLIENT_ID": "i", "GOOGLE_OAUTH_CLIENT_SECRET": "s", "GOOGLE_CALENDAR_REDIRECT_URI": "http://x/cb"}
    assert export.configured(full) is True
    assert export.configured({**full, "LOCAL_DEMO_MODE": True}) is True
    assert export.configured({**full, "GOOGLE_OAUTH_CLIENT_SECRET": ""}) is False
    assert export.configured({}) is False


@pytest.fixture()
def app():
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True,
                      "WTF_CSRF_ENABLED": False, "TWO_FACTOR_REQUIRED": False})
    with app.app_context():
        db.create_all()
        user = User(username="ggl1", display_name="合成學生", role="student")
        user.set_password("pw-123456789")
        db.session.add(user)
        db.session.flush()
        db.session.add(StudentProfile(user_id=user.id, student_no="ggl1", class_name="資五甲", admission_year=111))
        db.session.add(SystemSetting(key=check_dates.FIRST_KEY, value="2026-12-18"))
        db.session.commit()
        yield app


def configure(app):
    app.config.update(GOOGLE_OAUTH_CLIENT_ID="fake-id", GOOGLE_OAUTH_CLIENT_SECRET="fake-secret",
                      GOOGLE_CALENDAR_REDIRECT_URI="http://127.0.0.1/student/calendar/google/callback")


def login(app):
    client = app.test_client()
    client.post("/login", data={"username": "ggl1", "password": "pw-123456789"})
    return client


def calendar_section(html):
    start = html.index('id="calendar"')
    return html[start:html.index("</section>", start)]


def test_page_shows_one_primary_button_and_hides_the_rest_in_details(app):
    configure(app)
    section = calendar_section(login(app).get("/student/schedule").get_data(as_text=True))
    assert 'action="/student/calendar/google"' in section and "同步到我的 Google 日曆" in section
    assert section.index('action="/student/calendar/google"') < section.index("<details")
    advanced = section[section.index("<details"):]
    assert "下載 ICS 檔案" in advanced and "calendar-subscription-url" in advanced
    assert 'target="_blank"' not in section  # 手機不另開視窗


def test_page_says_how_to_use_it_and_how_the_three_ways_differ(app):
    """2026-12-14 使用者：入口和用法要講清楚。按鈕、標題、月曆選單用同一個說法；三種方式差在哪列成一張表。"""
    configure(app)
    html = login(app).get("/student/schedule").get_data(as_text=True)
    section = calendar_section(html)
    assert "加入 Google 日曆</button>" not in section                 # 原本標題寫「同步」、按鈕寫「加入」
    for words in ("用自己的 Google 帳號同意", "再按一次", "不會跟著刪"):   # 怎麼用、改了之後怎麼辦、刪除不會同步
        assert words in section
    table = section[section.index('aria-label="三種方式差在哪"'):]
    for words in ("同步到我的 Google 日曆", "訂閱網址", "下載 ICS 檔案", "含我自己新增的行程", "會自己更新"):
        assert words in table
    assert section.count("<details") == 1                              # 不要一層包一層：訂閱網址的管理不再另外收一層


def test_page_without_credentials_shows_disabled_button_and_keeps_fallbacks(app):
    section = calendar_section(login(app).get("/student/schedule").get_data(as_text=True))
    assert "disabled" in section and "尚未啟用" in section
    assert "下載 ICS 檔案" in section and "calendar-subscription-url" in section


def test_callback_syncs_whole_calendar_and_reports_counts(app, monkeypatch):
    configure(app)
    client = login(app)
    client.post("/student/calendar/events", data={"title": "我的報告", "day": "2026-12-03", "end_day": "2026-12-05",
                                                    "category": "school"})
    sent = []
    monkeypatch.setattr(export, "exchange_code", lambda config, code: "fake-token")
    monkeypatch.setattr(export, "sync_events", lambda token, sid, events: (sent.extend(events) or (3, 2)))
    state = parse_qs(urlsplit(client.post("/student/calendar/google").location).query)["state"][0]
    response = client.get("/student/calendar/google/callback", query_string={"state": state, "code": "c"},
                          follow_redirects=True)
    names = [e["name"] for e in sent]
    assert "我的報告" in names and any(n.startswith("畢業檢核：") for n in names)
    assert any(n.startswith("二技技優甄審：") for n in names)
    page = response.get_data(as_text=True)
    assert "新增 3 筆" in page and "更新 2 筆" in page


def test_personal_event_notes_stay_out_of_the_ics_feed(app):
    client = login(app)
    client.post("/student/calendar/events", data={"title": "私人", "day": "2026-12-03", "category": "personal",
                                                    "note": "秘密備註"})
    client.get("/student/schedule")
    db.session.expire_all()
    token = User.query.filter_by(username="ggl1").one().calendar_token
    assert "秘密備註" not in app.test_client().get(f"/calendar/{token}.ics").get_data(as_text=True)
