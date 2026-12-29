"""備審時間線的行事曆訂閱（.ics，2026-11-12）。

每位學生一條私密網址（users.calendar_token），在 Google 日曆「從網址新增」貼上即可，之後自動更新
（Google 大約數小時到一天重抓一次）。不需要 Google 權限、不存學生的 Google 權杖。
內容：二技技優甄審最新日程、目標校系各管道日程（重複的只列一次）、教務處兩次畢業檢核日期。
只放日程名稱與官方連結，不放成績或個資。提醒時間由學生在日曆裡自己設定。
"""

import secrets
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode

from app.extensions import db

TAIPEI = timedelta(hours=8)
PRODID = "-//資管科智慧學習歷程系統//備審時間線//ZH-TW"


# 功能 S-50｜共用程式
def ensure_token(user):
    if not user.calendar_token:
        user.calendar_token = secrets.token_urlsafe(24)
    return user.calendar_token


# 重新產生行事曆訂閱網址（舊的網址會失效）
# 功能 S-51｜共用程式
def reset_token(user):
    user.calendar_token = secrets.token_urlsafe(24)
    return user.calendar_token


# 用行事曆訂閱網址裡的代碼找出是哪位學生
# 讀寫的資料表：使用者帳號
# 功能 C-36｜共用程式
def find_student(token):
    from app.models import User
    if not token or len(token) > 64:
        return None
    user = User.query.filter_by(calendar_token=token).first()
    if user is None or user.role != "student" or not user.is_active:
        return None
    return user


# 讀寫的資料表：招生時程、學生升學目標、系統設定
# 功能 C-36、S-50、S-51、S-52｜共用程式
def collect_events(student):
    """回傳 [{uid, name, start, end, all_day, description, url}]，時間為台灣時間。"""
    from app.models import StudentTarget
    from app.services.admission_schedule import latest_timeline, timeline

    events, seen = [], set()

    def add_timeline(tl, prefix):
        if not tl:
            return
        key = (tl["channel"], tl["year"])
        if key in seen:
            return
        seen.add(key)
        note = "（去年日程，僅供參考）" if tl.get("reference") else ""
        for index, event in enumerate(tl["events"]):
            events.append({
                "uid": f"adm-{tl['channel']}-{tl['year']}-{index}",
                "name": f"{prefix}{event['name']}{note}",
                "start": event["start"], "end": event["end"], "all_day": False,
                "description": event.get("note") or "", "url": event.get("source") or "",
                "page": event.get("page"),
            })

    add_timeline(latest_timeline("skill_review"), "二技技優甄審：")
    targets = StudentTarget.query.filter_by(student_id=student.id, is_favorite=False).order_by(StudentTarget.selected_at).all()
    for target in targets:
        tl = timeline(target.program)
        if tl:
            add_timeline(tl, f"{tl['channel_label']}：")
    events.extend(tcte_events())
    events.extend(check_events())
    return events


# 讀寫的資料表：招生時程
# 功能 C-07｜共用程式
def shared_admission_events():
    """全體共用的招生日程（老師、科辦、管理員的行事曆也看得到；11-27 使用者：全體行事曆都沒有二技日程）。

    只放全國共用的二技技優甄審日程與統測日期；各校自辦的管道、學生個人的目標校系不放。
    """
    from app.services.admission_schedule import latest_timeline
    events = []
    tl = latest_timeline("skill_review")
    if tl:
        note = "（去年日程，僅供參考）" if tl.get("reference") else ""
        for index, event in enumerate(tl["events"]):
            events.append({
                "uid": f"adm-{tl['channel']}-{tl['year']}-{index}",
                "name": f"二技技優甄審：{event['name']}{note}",
                "start": event["start"], "end": event["end"], "all_day": False,
                "description": event.get("note") or "", "url": event.get("source") or "",
                "page": event.get("page"),
            })
    return events + tcte_events()


# 功能 C-07、C-36、S-50、S-51、S-52｜共用程式
def tcte_events():
    """二技統測的報名期間與考試日（日期由管理員維護，見 upkeep_values.DATES）。"""
    from app.services import pathways, upkeep_values
    one_day = timedelta(days=1)
    # 12-02：改用二技統測日期（五專生考的是二技統測，見 upkeep_values.DATES）
    two = upkeep_values.exam_dates("two")
    year, start, end, exam = two["year"], two["start"], two["end"], two["exam"]
    day = lambda d: datetime(d.year, d.month, d.day)  # noqa: E731
    return [
        {"uid": f"tcte-{year}-apply-{start.isoformat()}", "name": f"{year} 學年度二技統測：報名",
         "start": day(start), "end": day(end) + one_day, "all_day": True,
         "description": "二技統一入學測驗網路報名（是否採計看各校簡章；技優甄審不用）。",
         "url": pathways.TWO_YEAR_URL},
        {"uid": f"tcte-{year}-exam-{exam.isoformat()}", "name": f"{year} 學年度二技統測：考試",
         "start": day(exam), "end": None, "all_day": True,
         "description": "二技統一入學測驗考試日。", "url": pathways.TWO_YEAR_URL},
    ]


# 讀寫的資料表：系統設定
# 功能 C-07、C-36、S-50、S-51、S-52｜共用程式
def check_events():
    """教務處兩次畢業檢核日期（全校共同，所有角色的行事曆都看得到）。"""
    from app.services import check_dates
    events = []
    dates = check_dates.dates()
    for name in ("first", "second"):
        when = dates.get(name)
        if when:
            events.append({"uid": f"gradcheck-{name}-{when.isoformat()}", "name": f"畢業檢核：{check_dates.LABELS[name]}",
                           "start": datetime(when.year, when.month, when.day), "end": None, "all_day": True,
                           "description": "教務處畢業資格檢核，請先確認成績與證照都已上傳。", "url": ""})
    return events


def _escape(text):
    return (text or "").replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def _utc(local):
    return (local - TAIPEI).strftime("%Y%m%dT%H%M%SZ")


# 功能 S-50｜共用程式
def google_event_url(event):
    """開啟單筆事件的 Google 日曆新增畫面。"""
    start, end = event["start"], event["end"]
    if event["all_day"]:
        first = start.date()
        last = end.date() if end else first
        dates = f"{first:%Y%m%d}/{last + timedelta(days=1):%Y%m%d}"
    else:
        dates = f"{_utc(start)}/{_utc(end or start + timedelta(hours=1))}"
    query = urlencode({
        "action": "TEMPLATE", "text": event["name"], "dates": dates, "ctz": "Asia/Taipei",
    })
    return f"https://calendar.google.com/calendar/render?{query}"


def _fold(line):
    """RFC 5545：每行最多 75 個位元組，續行以空白開頭。"""
    raw = line.encode("utf-8")
    if len(raw) <= 75:
        return line
    parts, current = [], b""
    for char in line:
        encoded = char.encode("utf-8")
        if len(current) + len(encoded) > (75 if not parts else 74):
            parts.append(current.decode("utf-8"))
            current = b""
        current += encoded
    parts.append(current.decode("utf-8"))
    return "\r\n ".join(parts)


# 產生行事曆檔（.ics），讓手機或 Google 行事曆訂閱
# 讀寫的資料表：招生時程、學生升學目標、系統設定
# 功能 C-36、S-52｜共用程式
def build_ics(student, events=None, now=None):
    events = collect_events(student) if events is None else events
    stamp = (now or datetime.now(timezone.utc)).strftime("%Y%m%dT%H%M%SZ")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", f"PRODID:{PRODID}", "CALSCALE:GREGORIAN", "METHOD:PUBLISH",
             "X-WR-CALNAME:資管科備審時間線", "X-WR-TIMEZONE:Asia/Taipei", "REFRESH-INTERVAL;VALUE=DURATION:PT12H",
             "X-PUBLISHED-TTL:PT12H"]
    for event in events:
        lines += ["BEGIN:VEVENT", f"UID:{event['uid']}-{student.id}@ukn-portfolio", f"DTSTAMP:{stamp}"]
        if event["all_day"]:
            day = event["start"].date()
            lines += [f"DTSTART;VALUE=DATE:{day.strftime('%Y%m%d')}",
                      f"DTEND;VALUE=DATE:{(day + timedelta(days=1)).strftime('%Y%m%d')}"]
        else:
            end = event["end"] or event["start"] + timedelta(hours=1)
            lines += [f"DTSTART:{_utc(event['start'])}", f"DTEND:{_utc(end)}"]
        lines.append(f"SUMMARY:{_escape(event['name'])}")
        if event["description"]:
            lines.append(f"DESCRIPTION:{_escape(event['description'])}")
        if event["url"]:
            lines.append(f"URL:{event['url']}")
        lines.append("END:VEVENT")
    lines.append("END:VCALENDAR")
    return "\r\n".join(_fold(line) for line in lines) + "\r\n"


# 確保有訂閱代碼並存進資料庫
# 功能 S-50｜共用程式
def commit_token(user):
    ensure_token(user)
    db.session.commit()
    return user.calendar_token
