"""學生行事曆的分類、顏色與自己新增的行程。

官方日程（招生、畢業檢核）由系統產生；學生自己新增的行程只有本人看得到，不進 ICS 訂閱與 Google 清單。
"""
from datetime import date, datetime, time, timedelta

from app.models import StudentCalendarEvent

# 分類：key → (名稱, 預設色, 是否可由學生新增)
CATEGORIES = {
    "admission": "招生日程",
    "check": "畢業檢核",
    "school": "校內報告",
    "exam": "考試與證照",
    "personal": "個人行程",
}
CREATABLE = ("school", "exam", "personal")
DEFAULT_COLOR = {"admission": "teal", "check": "amber", "school": "blue", "exam": "brick", "personal": "olive"}
COLORS = {"teal": "青綠", "amber": "琥珀", "blue": "灰藍", "brick": "磚紅", "olive": "橄欖", "stone": "石灰"}
MAX_SPAN_DAYS = 366


def _date(value):
    try:
        day = date.fromisoformat(value or "")
    except ValueError:
        return None
    return day if 1901 <= day.year <= 9998 and day.isoformat() == value else None


def _time(value, message):
    if not value:
        return None
    try:
        return datetime.strptime(value, "%H:%M").time()
    except ValueError:
        raise ValueError(message) from None


def fields(form):
    title = (form.get("title") or "").strip()
    day = _date(form.get("day"))
    category = form.get("category")
    if not title or len(title) > 120 or day is None or category not in CREATABLE:
        raise ValueError("請填寫行程名稱、日期和分類。")
    end_day = None
    if form.get("end_day"):
        end_day = _date(form.get("end_day"))
        if end_day is None or end_day < day or (end_day - day).days > MAX_SPAN_DAYS:
            raise ValueError("結束日期要在開始日期當天或之後，最長一年。")
        if end_day == day:
            end_day = None
    start_time = _time(form.get("time"), "請填寫有效的開始時間。")
    end_time = _time(form.get("end_time"), "請填寫有效的結束時間。")
    if end_time and not start_time:
        raise ValueError("要先填開始時間，才能填結束時間。")
    if end_time and end_day is None and end_time < start_time:
        raise ValueError("結束時間不能早於開始時間。")
    color = form.get("color") or None
    if color is not None and color not in COLORS:
        raise ValueError("請從提供的顏色中選擇。")
    note = (form.get("note") or "").strip()
    if len(note) > 500:
        raise ValueError("備註最多 500 字。")
    return dict(title=title, day=day, end_day=end_day, category=category, color=color,
                start_time=start_time, end_time=end_time, note=note or None)


def event_query(student):
    return StudentCalendarEvent.query.filter_by(student_id=student.id)


def official_events(student):
    """系統日程加上分類：畢業檢核獨立一類，其餘（二技、目標校系）歸招生日程。"""
    from app.services.calendar_feed import collect_events
    return [{**event, "category": "check" if event["uid"].startswith("gradcheck") else "admission"}
            for event in collect_events(student)]


def personal_events(student):
    rows = event_query(student).order_by(StudentCalendarEvent.day, StudentCalendarEvent.id)
    for row in rows:
        start = datetime.combine(row.day, row.start_time or time.min)
        last = row.end_day or row.day
        end = datetime.combine(last, row.end_time) if row.end_time else (
            datetime.combine(last + timedelta(days=1), time.min) if row.end_day or not row.start_time else None)
        yield {
            "uid": f"personal-{row.uid}", "name": row.title, "start": start, "end": end,
            "all_day": row.start_time is None, "description": row.note or "", "url": "",
            "category": row.category, "color": row.color, "id": row.id,
            "fields": row,
        }


def all_events(student):
    return official_events(student) + list(personal_events(student))
