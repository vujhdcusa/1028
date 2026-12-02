"""招生時程頁的月曆：把行程排進月份格子，並整理點選日期後的詳情。

資料來源與下方日程清單、ICS 訂閱相同（`calendar_feed.collect_events`），所以日程裡的日期一定會出現在月曆。
"""
from calendar import Calendar
from datetime import date, datetime, time, timedelta


# 把網址上的月份文字轉成日期
# 功能 C-07、S-50｜共用程式
def parse_month(value):
    try:
        year, month = (int(part) for part in (value or "").split("-"))
        return date(year, month, 1) if 1901 <= year <= 9998 else None
    except (ValueError, TypeError):
        return None


# 把網址上的日期文字轉成日期
# 功能 C-07、S-50｜共用程式
def parse_day(value):
    try:
        day = date.fromisoformat(value or "")
    except ValueError:
        return None
    return day if 1901 <= day.year <= 9998 and day.isoformat() == value else None


def _event_days(event):
    """行程佔用的日期；結束時間剛好是午夜 00:00 時，不算到隔天。"""
    start = event["start"]
    end = event.get("end") or start
    if end > start and end.time() == time.min:
        end -= timedelta(seconds=1)
    first, last = start.date(), max(end.date(), start.date())
    return [first + timedelta(days=n) for n in range((last - first).days + 1)]


def _meta(event):
    from app.services.student_calendar import CATEGORIES, COLORS, DEFAULT_COLOR
    category = event.get("category", "admission")
    color = event.get("color") if event.get("color") in COLORS else DEFAULT_COLOR.get(category, "teal")
    return {"category": category, "category_label": CATEGORIES.get(category, ""), "color": color}


def _source_link(event):
    """出處網址；有頁碼時加 #page=N，瀏覽器的 PDF 檢視器會直接跳到那一頁。"""
    url, page = event.get("url") or "", event.get("page")
    if url and page and "#" not in url and url.lower().split("?")[0].endswith(".pdf"):
        return f"{url}#page={page}"
    return url


def _when(event):
    fmt = "%Y/%m/%d" if event.get("all_day") else "%Y/%m/%d %H:%M"
    start, end = event["start"], event.get("end")
    if end and end > start and end.time() == time.min and event.get("all_day"):
        end -= timedelta(days=1)  # 整天行程的結束是隔天 00:00，顯示成最後一天
    text = start.strftime(fmt)
    if end and end != start and (not event.get("all_day") or end.date() != start.date()):
        text += " 至 " + end.strftime(fmt)
    return text


def _state(event, today):
    days = _event_days(event)
    if days[-1] < today:
        return "past"
    return "current" if days[0] <= today else "upcoming"


def _countdown(event, today):
    state = _state(event, today)
    if state == "past":
        return "已結束"
    if state == "upcoming":
        return f"還有 {(event['start'].date() - today).days} 天"
    last = _event_days(event)[-1]
    return "進行中，今天結束" if last == today else f"進行中，{last.month}/{last.day} 結束"


# 功能 C-07、S-50｜共用程式
def default_month(events, today):
    """預設月份：本月；本月沒有任何行程、但之後還有時，跳到下一筆行程所在月份。"""
    this_month = today.replace(day=1)
    days = sorted({day for event in events for day in _event_days(event)})
    if any(day.replace(day=1) == this_month for day in days):
        return this_month
    upcoming = [day for day in days if day >= today]
    return upcoming[0].replace(day=1) if upcoming else this_month


# 整理月曆畫面每一天的事件
# 功能 C-07、S-50｜共用程式
def build_month(events, month, selected=None, today=None):
    today = today or date.today()
    by_day = {}
    for event in sorted(events, key=lambda e: e["start"]):
        for day in _event_days(event):
            by_day.setdefault(day, []).append(event)
    weeks = []
    for week in Calendar(firstweekday=6).monthdatescalendar(month.year, month.month):
        row = []
        for day in week:
            items = by_day.get(day, [])
            row.append({
                "day": day, "in_month": day.month == month.month, "is_today": day == today,
                "is_selected": day == selected, "count": len(items),
                "items": [{"uid": e["uid"], "name": e["name"], "short": _cell_label(e["name"]),
                           "state": _state(e, today), **_meta(e),
                           "time": e["start"].strftime("%H:%M") if not e.get("all_day") and e["start"].date() == day and e["start"].time() != time.min else ""}
                          for e in items],
            })
        weeks.append(row)
    detail = [
        {"uid": e["uid"], "name": e["name"], "when": _when(e), "state": _state(e, today), "countdown": _countdown(e, today), "note": e.get("description") or "",
         "url": _source_link(e), "page": e.get("page"), "row": e.get("fields"),
         "link_label": e.get("link_label"), **_meta(e)}
        for e in by_day.get(selected, [])
    ] if selected else []
    # 本月行程清單：沒點日期時在旁邊直接列出，不用一格一格點；跨天的行程只列一次，排在本月第一天
    agenda, seen = [], set()
    for day in sorted(d for d in by_day if d.year == month.year and d.month == month.month):
        for e in by_day[day]:
            if e["uid"] in seen:
                continue
            seen.add(e["uid"])
            agenda.append({"uid": e["uid"], "name": e["name"], "day": day, "when": _when(e),
                           "state": _state(e, today), "countdown": _countdown(e, today), **_meta(e)})
    # 11-27 使用者：本月行程之外，也列出這個月以後最近的幾筆（還沒結束的），點了跳到那個月那一天
    month_end = (month.replace(day=28) + timedelta(days=4)).replace(day=1)
    later = []
    for e in sorted(events, key=lambda e: e["start"]):
        start_day = e["start"].date()
        if start_day >= month_end and e["uid"] not in seen and _state(e, today) != "past":
            seen.add(e["uid"])
            later.append({"uid": e["uid"], "name": e["name"], "day": start_day, "when": _when(e),
                          "state": _state(e, today), "countdown": _countdown(e, today), **_meta(e)})
            if len(later) >= LATER_LIMIT:
                break
    return {
        "month": month, "weeks": weeks, "selected": selected, "detail": detail, "agenda": agenda, "later": later,
        "prev": (month - timedelta(days=1)).replace(day=1),
        "next": (month.replace(day=28) + timedelta(days=4)).replace(day=1),
        "today": today, "soon": soon(events, today),
    }


LATER_LIMIT = 8
SOON_LATER_LIMIT = 3


# 功能 C-07、S-50｜共用程式
def soon(events, today):
    """手機版行事曆的「本週＋下週」清單（週日起算）：只列還沒結束的，進行中的算在今天；
    兩週以後再列最近幾筆，清單才不會是空的。"""
    start = today - timedelta(days=(today.weekday() + 1) % 7)
    this_end, next_start, next_end = (start + timedelta(days=n) for n in (6, 7, 13))
    this_week, next_week, later = [], [], []
    for e in sorted(events, key=lambda e: e["start"]):
        if _state(e, today) == "past":
            continue
        day = max(e["start"].date(), today)
        rows = this_week if day <= this_end else next_week if day <= next_end else later
        if rows is later and len(later) >= SOON_LATER_LIMIT:
            continue
        rows.append({"uid": e["uid"], "name": e["name"], "short": _short(e["name"]), "tag": _tag(e["name"]),
                     "day": day, "when": _when(e), "state": _state(e, today),
                     "countdown": _countdown(e, today), **_meta(e)})
    return [
        {"key": "this", "label": "本週", "range": f"{start.month}/{start.day}～{this_end.month}/{this_end.day}", "rows": this_week},
        {"key": "next", "label": "下週", "range": f"{next_start.month}/{next_start.day}～{next_end.month}/{next_end.day}", "rows": next_week},
        {"key": "later", "label": "之後", "range": "", "rows": later},
    ]


# 功能 C-07、S-50｜共用程式
def upcoming(events, today, limit=3):
    """「接下來」清單：還沒結束的行程依開始時間排，取前幾筆；進行中的行程跳到今天那格。"""
    rows = sorted((e for e in events if _state(e, today) != "past"), key=lambda e: e["start"])[:limit]
    return [
        {"uid": e["uid"], "name": e["name"], "short": _short(e["name"]), "tag": _tag(e["name"]), "when": _when(e),
         "state": _state(e, today), "countdown": _countdown(e, today),
         "day": max(e["start"].date(), today), "brief": _brief(e), **_meta(e)}
        for e in rows
    ]


def _short(name):
    """「接下來」的標題：拿掉管道前綴（管道改用標題前的小標籤顯示）。"""
    head, sep, rest = name.partition("：")
    return rest if sep else name


TAG_NAMES = {"二技技優甄審": "二技技優"}


def _tag(name):
    """「接下來」標題前的小標籤：行程屬於哪個管道（11-27 使用者：要看得出是什麼類別）。
    二技技優甄審 → 二技技優；116 學年度統測 → 統測；學生的目標校系管道照原名；自己的行程沒有標籤。"""
    head, sep, _rest = name.partition("：")
    if not sep:
        return ""
    if head.endswith("統測"):
        return "統測"
    return TAG_NAMES.get(head, head)


CELL_TAGS = {"二技技優": "技優"}


def _cell_label(name):
    """月曆格子裡的短字：格子窄，管道用更短的標籤，例如「統測｜報名」「技優｜網路報名」（滑過看完整名稱）。"""
    tag = _tag(name)
    return f"{CELL_TAGS.get(tag, tag)}｜{_short(name)}" if tag else name


def _brief(event):
    """「接下來」日期塊旁的補充：幾點開始，跨天的寫到哪天（日期本身已經在日期塊上）。"""
    days = _event_days(event)
    parts = []
    if not event.get("all_day") and event["start"].time() != time.min:
        parts.append(event["start"].strftime("%H:%M"))
    if len(days) > 1:
        parts.append(f"到 {days[-1].month}/{days[-1].day}")
    return " ".join(parts)
