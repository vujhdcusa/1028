"""經學生授權後，將目前的時程加入其 Google 主日曆。"""
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from urllib.parse import urlencode

import requests

from app.services.calendar_feed import TAIPEI
from app.services.school_google_login import AUTH_URL, TOKEN_URL

SCOPE = "https://www.googleapis.com/auth/calendar.events.owned"
EVENTS_URL = "https://www.googleapis.com/calendar/v3/calendars/primary/events"


# Google 行事曆匯出的金鑰是否設定好
# 功能 S-50、S-51｜共用程式
def configured(config):
    return all(config.get(key) for key in (
        "GOOGLE_OAUTH_CLIENT_ID", "GOOGLE_OAUTH_CLIENT_SECRET", "GOOGLE_CALENDAR_REDIRECT_URI"
    ))  # 只看憑證有沒有填；展示站填了憑證也會真的授權


# 產生 Google 行事曆授權網址
# 功能 S-51｜共用程式
def authorization_url(config, state):
    return AUTH_URL + "?" + urlencode({
        "client_id": config["GOOGLE_OAUTH_CLIENT_ID"],
        "redirect_uri": config["GOOGLE_CALENDAR_REDIRECT_URI"],
        "response_type": "code",
        "scope": SCOPE,
        "state": state,
        "prompt": "select_account",
    })


# 用 Google 回傳的授權碼換取存取權杖
# 功能 S-51｜共用程式
def exchange_code(config, code):
    response = requests.post(TOKEN_URL, data={
        "code": code,
        "client_id": config["GOOGLE_OAUTH_CLIENT_ID"],
        "client_secret": config["GOOGLE_OAUTH_CLIENT_SECRET"],
        "redirect_uri": config["GOOGLE_CALENDAR_REDIRECT_URI"],
        "grant_type": "authorization_code",
    }, timeout=10)
    response.raise_for_status()
    return response.json()["access_token"]


# 功能 S-51｜共用程式
def event_payload(student_id, event):
    start = event["start"]
    if event["all_day"]:
        day = start.date()
        end = event["end"]
        if end is None or end <= start:
            exclusive = day + timedelta(days=1)
        else:  # 整天行程的結束是「最後一天的隔天 00:00」；若結束日有時間，涵蓋到結束日當天
            exclusive = end.date() if end.time() == datetime.min.time() else end.date() + timedelta(days=1)
        starts, ends = {"date": day.isoformat()}, {"date": exclusive.isoformat()}
    else:
        tz = timezone(TAIPEI)
        end = event["end"] or start + timedelta(hours=1)
        starts, ends = ({"dateTime": when.replace(tzinfo=tz).isoformat()} for when in (start, end))
    return {
        "id": sha256(f"ukn-portfolio:{student_id}:{event['uid']}".encode()).hexdigest(),
        "summary": event["name"],
        "description": "\n".join(part for part in (event["description"], event["url"]) if part),
        "start": starts,
        "end": ends,
    }


# 功能 S-51｜共用程式
def sync_events(token, student_id, events):
    """把整份行程送到學生自己的 Google 主日曆：沒有的新增，已經在的（同一個編號）更新。回傳 (新增, 更新)。"""
    headers = {"Authorization": f"Bearer {token}"}
    added = updated = 0
    for event in events:
        payload = event_payload(student_id, event)
        response = requests.post(EVENTS_URL, headers=headers, json=payload, timeout=5)
        if response.status_code == 409:
            response = requests.patch(f"{EVENTS_URL}/{payload['id']}", headers=headers, json=payload, timeout=5)
            response.raise_for_status()
            updated += 1
        else:
            response.raise_for_status()
            added += 1
    return added, updated
