"""學生行事曆的分類、顏色與自己新增的行程。

官方日程（招生、畢業檢核）由系統產生；學生自己新增的行程只有本人看得到，不進 ICS 訂閱與 Google 清單。
"""
import re
from datetime import date, datetime, time, timedelta

from app.models import StudentCalendarEvent
from app.services import input_guard

# 分類：key → (名稱, 預設色, 是否可由學生新增)
CATEGORIES = {
    "admission": "招生日程",
    "target": "目標校系日期",
    "check": "畢業檢核",
    "school": "校內報告",
    "exam": "考試與證照",
    "personal": "個人行程",
    "review": "改善建議期限",
    "notice": "校內公告",
}
CREATABLE = ("school", "exam", "personal")
DEFAULT_COLOR = {"admission": "teal", "target": "blue", "check": "amber", "school": "olive", "exam": "brick",
                 "personal": "stone", "review": "blue",
                 "notice": "rose"}
COLORS = {"teal": "青綠", "amber": "琥珀", "blue": "灰藍", "brick": "磚紅", "olive": "橄欖", "stone": "石灰", "rose": "玫瑰"}
# 老師、科辦、管理員：11-27 起也有全體共用的招生日程（二技技優甄審、統測）；目標校系是學生個人的，不放
STAFF_CATEGORIES = ("admission", "check", "notice", "review", "school", "exam", "personal")
# 改善建議期限是老師與主任的工作，學生的篩選不列
STUDENT_CATEGORIES = tuple(key for key in CATEGORIES if key != "review")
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
    if not re.fullmatch(r"\d{2}:\d{2}", value):  # 12-01 防呆：只收 09:30 這種寫法（以前 9:7 也會收）
        raise ValueError(message)
    try:
        return datetime.strptime(value, "%H:%M").time()
    except ValueError:
        raise ValueError(message) from None


# 從表單讀出行事曆事件的欄位並檢查
# 功能 C-07、S-50、S-51｜共用程式
def fields(form, keep=(), keep_time=None):
    title = (form.get("title") or "").strip()
    day = _date(form.get("day"))
    category = form.get("category")
    # 12-02 走查（清單第 16 項）：分開說明是哪一欄不對，不再一律「請填寫行程名稱、日期和分類」
    if not title:
        raise ValueError("請填寫行程名稱。")
    if len(title) > 120:
        raise ValueError("行程名稱最多 120 字。")
    if day is None:
        raise ValueError("請選擇有效的開始日期。")
    if category not in CREATABLE:
        raise ValueError("請從選單選擇分類。")
    # 12-01 使用者決定：不能選已經過去的日子（只收今天起十年內）；編輯時原本的日期不改可以照存
    input_guard.check_upcoming(day, "日期", keep=keep)
    end_day = None
    if form.get("end_day"):
        end_day = _date(form.get("end_day"))
        if end_day is None:
            raise ValueError("請選擇有效的結束日期。")
        if end_day < day:
            raise ValueError(f"結束日期（{end_day.isoformat()}）不能早於開始日期（{day.isoformat()}）。")
        if (end_day - day).days > MAX_SPAN_DAYS:
            raise ValueError("跨天的行程最長一年，請把結束日期提前。")
        if end_day == day:
            end_day = None
    start_time = _time(form.get("time"), "請填寫有效的開始時間。")
    end_time = _time(form.get("end_time"), "請填寫有效的結束時間。")
    if end_time and not start_time:
        raise ValueError("要先填開始時間，才能填結束時間。")
    if end_time and end_day is None and end_time < start_time:
        raise ValueError("結束時間不能早於開始時間。")
    input_guard.check_time_upcoming(day, start_time, keep=keep_time)  # 12-01：今天已經過去的時間不能選
    color = form.get("color") or None
    if color is not None and color not in COLORS:
        raise ValueError("請從提供的顏色中選擇。")
    note = (form.get("note") or "").strip()
    if len(note) > 500:
        raise ValueError("備註最多 500 字。")
    return dict(title=title, day=day, end_day=end_day, category=category, color=color,
                start_time=start_time, end_time=end_time, note=note or None)


def _source(form):
    """各校日期的出處：網址只收 http／https，頁碼 1～9999。兩個都是選填。"""
    url = (form.get("source_url") or "").strip()
    if url and (len(url) > 500 or not url.lower().startswith(("http://", "https://"))):
        raise ValueError("出處網址要以 http:// 或 https:// 開頭，最長 500 字。")
    raw_page = (form.get("source_page") or "").strip()
    if raw_page and not (raw_page.isdigit() and 1 <= int(raw_page) <= 9999):
        raise ValueError("簡章頁碼請填 1 到 9999 的數字。")
    return url or None, int(raw_page) if raw_page else None


# 功能 S-50｜共用程式
def target_fields(form, program):
    """學生在「我的目標校系」填的各校自訂日期：名稱前面自動加校系，分類固定為目標校系日期。"""
    label = (form.get("label") or "").strip()
    if not label or len(label) > 60:
        raise ValueError("請填寫日期的名稱（例如報名截止）。")
    values = fields({**form.to_dict(), "title": label, "category": "personal", "end_time": "", "color": ""})
    values["title"] = f"{program.school_name} {program.department_name}：{label}"[:120]
    values["category"] = "target"
    values["source_url"], values["source_page"] = _source(form)
    return values


# 查學生自己的行事曆事件
# 讀寫的資料表：學生行事曆
# 功能 C-07、S-50、S-51｜共用程式
def event_query(student):
    return StudentCalendarEvent.query.filter_by(student_id=student.id)


# 讀寫的資料表：招生時程、學生升學目標、系統設定
# 功能 S-50、S-51｜共用程式
def official_events(student):
    """系統日程加上分類：畢業檢核獨立一類，其餘（二技、目標校系）歸招生日程。"""
    from app.services.calendar_feed import collect_events
    return [{**event, "category": official_category(event)} for event in collect_events(student)]


# 功能 C-07、S-50、S-51｜共用程式
def official_category(event):
    """系統日程的分類（決定顏色與篩選）：畢業檢核、統測（考試與證照，11-27 和二技分顏色）、其餘歸招生日程。"""
    uid = event["uid"]
    if uid.startswith("gradcheck"):
        return "check"
    if uid.startswith("tcte"):
        return "exam"
    return "admission"


# 讀寫的資料表：學生行事曆
# 功能 C-07、S-50、S-51｜共用程式
def personal_events(student):
    rows = event_query(student).order_by(StudentCalendarEvent.day, StudentCalendarEvent.id)
    for row in rows:
        start = datetime.combine(row.day, row.start_time or time.min)
        last = row.end_day or row.day
        end = datetime.combine(last, row.end_time) if row.end_time else (
            datetime.combine(last + timedelta(days=1), time.min) if row.end_day or not row.start_time else None)
        yield {
            "uid": f"personal-{row.uid}", "name": row.title, "start": start, "end": end,
            "all_day": row.start_time is None, "description": row.note or "", "url": row.source_url or "",
            "page": row.source_page,
            "category": row.category, "color": row.color, "id": row.id,
            "fields": row,
        }


# 學生行事曆全部事件（官方日程、公告、自己的）
# 讀寫的資料表：招生時程、公告、學生行事曆、學生升學目標、系統設定
# 功能 S-50、S-51｜共用程式
def all_events(student):
    from app.services.announcement_service import calendar_events
    return official_events(student) + calendar_events(student) + list(personal_events(student))


# 這個身分可以選的行事曆分類
# 功能 C-07、S-50｜共用程式
def categories_for(user):
    keys = STUDENT_CATEGORIES if user.role == "student" else STAFF_CATEGORIES
    return {key: CATEGORIES[key] for key in keys}


# 功能 C-07｜共用程式
def filter_state(values, categories):
    """分類篩選：有 filtered 參數時只顯示勾選的分類（全不勾就是全部隱藏），沒有就全部顯示。"""
    if not values.get("filtered"):
        return set(categories), {}
    shown = [key for key in values.getlist("show") if key in categories]
    return set(shown), {"filtered": 1, "show": shown}


# 科辦行事曆要顯示的事件
# 讀寫的資料表：招生時程、公告、學生行事曆、系統設定、學期回顧、學期回顧建議
# 功能 C-07｜共用程式
def staff_events(user):
    from app.services.calendar_feed import check_events, shared_admission_events
    return ([{**event, "category": official_category(event)} for event in shared_admission_events()]
            + [{**event, "category": "check"} for event in check_events()]
            + announcement_events(user) + list(review_due_events(user)) + list(personal_events(user)))


# 讀寫的資料表：公告
# 功能 C-07｜共用程式
def announcement_events(user):
    """主任、副主任、科助發布、有日期的校內公告（11-27 使用者）：對象角色的行事曆都看得到。"""
    from app.services.announcement_service import calendar_events
    return calendar_events(user)


# 讀寫的資料表：學期回顧、學期回顧建議
# 功能 C-07｜共用程式
def review_due_events(user):
    """期末檢討「確認成立」的改善建議期限（11-27 使用者）：只給負責老師、建立這份檢討的人與科主任看，不給全體。"""
    from app.extensions import db
    from app.models import TermReview, TermReviewSuggestion
    from app.services import staff_roles
    query = (TermReviewSuggestion.query.join(TermReview, TermReviewSuggestion.review_id == TermReview.id)
             .filter(TermReviewSuggestion.status == "confirmed", TermReviewSuggestion.due_date.isnot(None)))
    if not staff_roles.is_chief(user):
        query = query.filter((TermReviewSuggestion.owner_id == user.id) | (TermReview.created_by_id == user.id))
    for row in query.order_by(TermReviewSuggestion.due_date, TermReviewSuggestion.id):
        owner = row.owner.display_name if row.owner else "未指定"
        review = db.session.get(TermReview, row.review_id)
        yield {
            "uid": f"review-{row.id}", "name": f"改善建議：{row.text}",
            "start": datetime.combine(row.due_date, time.min), "end": None, "all_day": True,
            "description": f"{review.scope_label} {review.term_label} 期末檢討；負責人：{owner}；這天是期限。",
            "url": "", "category": "review",
        }


# 讀寫的資料表：操作稽核紀錄、學生行事曆
# 功能 C-07｜共用程式
def save_event(user, form, event_id=None):
    """新增或修改自己的行程；別人的行程找不到（回傳 None 由呼叫端 404）。"""
    from uuid import uuid4

    from app.extensions import db
    from app.services import audit_service

    row = None
    if event_id:
        row = event_query(user).filter_by(id=event_id).first()
        if row is None or row.category == "target":
            return None
    values = fields(form, keep=(row.day,) if row else (), keep_time=(row.day, row.start_time) if row else None)
    if row is None:
        row = StudentCalendarEvent(student_id=user.id, uid=uuid4().hex, **values)
        db.session.add(row)
    else:
        for key, value in values.items():
            setattr(row, key, value)
    db.session.flush()
    audit_service.record(user, "calendar.event_save", "student_calendar_event", row.id)
    db.session.commit()
    return row


# 刪除自己的行事曆事件（留紀錄）
# 讀寫的資料表：操作稽核紀錄、學生行事曆
# 功能 C-07｜共用程式
def delete_event(user, event_id):
    from app.extensions import db
    from app.services import audit_service

    row = event_query(user).filter_by(id=event_id).first()
    if row is None:
        return None
    day = row.day
    audit_service.record(user, "calendar.event_delete", "student_calendar_event", row.id)
    db.session.delete(row)
    db.session.commit()
    return day
