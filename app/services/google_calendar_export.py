"""經學生授權後，將目前的時程加入其 Google 主日曆。"""
from datetime import timedelta, timezone
from hashlib import sha256
from urllib.parse import urlencode

import requests

from app.services.calendar_feed import TAIPEI
from app.services.school_google_login import AUTH_URL, TOKEN_URL

SCOPE = "https://www.googleapis.com/auth/calendar.events.owned"
EVENTS_URL = "https://www.googleapis.com/calendar/v3/calendars/primary/events"


def configured(config):
    return all(config.get(key) for key in (
        "GOOGLE_OAUTH_CLIENT_ID", "GOOGLE_OAUTH_CLIENT_SECRET", "GOOGLE_CALENDAR_REDIRECT_URI"
    )) and not config.get("LOCAL_DEMO_MODE")


def authorization_url(config, state):
    return AUTH_URL + "?" + urlencode({
        "client_id": config["GOOGLE_OAUTH_CLIENT_ID"],
        "redirect_uri": config["GOOGLE_CALENDAR_REDIRECT_URI"],
        "response_type": "code",
        "scope": SCOPE,
        "state": state,
        "prompt": "select_account",
    })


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


def event_payload(student_id, event):
    start = event["start"]
    if event["all_day"]:
        day = start.date()
        starts, ends = {"date": day.isoformat()}, {"date": (day + timedelta(days=1)).isoformat()}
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


def add_events(token, student_id, events):
    headers = {"Authorization": f"Bearer {token}"}
    added = existing = 0
    for event in events:
        payload = event_payload(student_id, event)
        response = requests.post(EVENTS_URL, headers=headers, json=payload, timeout=5)
        if response.status_code == 409:
            existing += 1
        else:
            response.raise_for_status()
            added += 1
    return added, existing
