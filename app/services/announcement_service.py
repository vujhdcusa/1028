"""二技公告（UC-25）：擬稿、發布、下架、已讀、截止日、導師提醒。

- 截止日一律由招生資料 Agent 核准的日程（admission_schedule.load_schedule）帶出；
  2026-11-09 使用者：「不是阿agent做辛酸的嗎？讓他去查阿，我還要人工改喔」——不提供人工輸入。
  日程裡找不到「寄送備審」項目時寫「簡章未載明」。
- 未讀提示沿用站內通知（Notification.link 指向公告內容頁），導覽列「通知」數字不用另做。
"""
from datetime import date, datetime, timezone

from app.services.teacher_names import with_title
from app.extensions import db
from app.models import (Announcement, AnnouncementRead, AuditLog, Notification, StudentTarget, User)
from app.services.admission_schedule import CHANNEL_LABELS, load_schedule
from app.services.journey_service import current_grade
from app.services import input_guard
from app.services.teacher_scope import students_for_teacher

READER_ROLES = ("student", "teacher", "staff")
# 2026-11-25 使用者決定：公告可以「公開在首頁」，沒登入也能看全文。不改資料表：在對象欄位多存一個 public
PUBLIC = "public"
SYSTEM = "system"  # 系統更新公告另外有自己的頁面（system_updates.py），這裡的清單都不列
SEND_REVIEW_KEYWORD = "寄送備審"
NOT_STATED = "簡章未載明"


def _now():
    return datetime.now(timezone.utc)


def _today():
    return date.today()


# 功能 A-33、C-04、C-07、F-03、S-50、S-51｜共用程式
def announcement_url(announcement):
    return f"/announcements/{announcement.id}"


def _md(value):
    return f"{value.month}/{value.day}"


def _span(start, end):
    if end is None or end.date() == start.date():
        return _md(start)
    return f"{_md(start)}–{_md(end)}"


def _log(actor, action, announcement, **detail):
    db.session.add(AuditLog(user_id=actor.id, action=action, target_type="announcement", target_id=announcement.id,
                            detail_json={"title": announcement.title, **detail}))


# ---- 管理員 ----

# 讀寫的資料表：招生時程、公告
# 功能 A-07｜共用程式
def draft_from_schedule(channel, year, actor):
    """依已核准的日程擬一則公告草稿；同管道同學年度已有草稿就更新它。"""
    events = load_schedule().get((channel, year), [])
    label = CHANNEL_LABELS.get(channel, channel)
    title = f"{year} 學年度{label}招生日程公告"
    lines = [f"{year} 學年度{label}的招生日程已公告，請依時程準備。", ""]
    lines += [f"・{event['name']}：{_span(event['start'], event['end'])}" for event in events]
    if not any(SEND_REVIEW_KEYWORD in event["name"] for event in events):
        lines.append(f"・寄送備審資料：{NOT_STATED}")
    body = "\n".join(lines)
    draft = Announcement.query.filter_by(kind="admission", channel=channel, admission_year=year, status="draft").first()
    if draft is None:
        draft = Announcement(kind="admission", channel=channel, admission_year=year, created_by=actor.id)
        db.session.add(draft)
    draft.title, draft.body = title, body
    db.session.commit()
    return draft


# 功能 A-32、A-33、F-02、F-03｜共用程式
def audience_value(audience):
    """表單勾選的對象 → 存進資料庫的字串（角色在前，公開首頁在最後）。"""
    chosen = set(audience)
    return ",".join([role for role in READER_ROLES if role in chosen] + ([PUBLIC] if PUBLIC in chosen else []))


DEPT = "dept"  # 校內公告（主任、副主任、科助發布）
KIND_PREFIX = {DEPT: "校內公告"}


# 功能 A-31、A-32、A-33、F-01、F-02、F-03｜共用程式
def can_manage(user):
    """誰能擬稿、發布、下架：管理員（二技公告）與科主任、副主任、科助（校內公告；2026-11-27 使用者決定）。"""
    from app.services import staff_roles
    return user is not None and (user.role == "admin" or staff_roles.is_chief(user) or staff_roles.is_assistant(user))


# 功能 A-32、F-02｜共用程式
def kind_for(user):
    return DEPT if user.role == "staff" else "admission"


# 公告標題前面的類別字樣（二技公告、校內公告）
# 功能 A-33、C-07、F-03、S-50、S-51｜共用程式
def prefix(announcement):
    return KIND_PREFIX.get(announcement.kind, "二技公告")


# 功能 A-32、A-33、F-02、F-03｜共用程式
def parse_dates(start_text, end_text, keep=()):
    """公告日期：可不填；結束日要在開始日當天或之後。回傳 (開始, 結束)。"""
    def one(text):
        text = (text or "").strip()
        if not text:
            return None
        try:
            day = date.fromisoformat(text)
        except ValueError:
            raise ValueError("日期格式不對") from None
        return input_guard.check_upcoming(day, "活動日期", keep=keep)  # 12-01 使用者：不能選過去，只收今天起十年內
    start, end = one(start_text), one(end_text)
    if end and not start:
        raise ValueError("要先填開始日期，才能填結束日期")
    if start and end and end < start:
        raise ValueError("結束日期要在開始日期當天或之後")
    return start, (end if end and end != start else None)


TITLE_MAX = 200
BODY_MAX = 5000


# 功能 A-32、A-33、F-02、F-03｜共用程式
def check_lengths(title, body):
    """12-02 夜間走查：標題輸入框限 200 字但伺服器沒檢查，307 字標題、2503 字內容都發布成功。"""
    if len(title.strip()) > TITLE_MAX:
        raise ValueError(f"標題最多 {TITLE_MAX} 字，現在是 {len(title.strip())} 字。")
    if len(body.strip()) > BODY_MAX:
        raise ValueError(f"內容最多 {BODY_MAX} 字，現在是 {len(body.strip())} 字。")


# 新增一則公告草稿（檢查標題、對象，日期合理才存）
# 讀寫的資料表：公告
# 功能 A-32、F-02｜共用程式
def create_manual(title, body, audience, actor, start=None, end=None):
    roles = [role for role in READER_ROLES if role in set(audience)]
    if not title.strip() or not roles:
        raise ValueError("標題和對象都要填")
    check_lengths(title, body)
    announcement = Announcement(kind=kind_for(actor), title=title.strip(), body=body.strip(),
                                audience=audience_value(audience), created_by=actor.id,
                                event_start=start, event_end=end)
    db.session.add(announcement)
    db.session.commit()
    return announcement


# 讀寫的資料表：操作稽核紀錄、通知、使用者帳號
# 功能 A-33、F-03｜共用程式
def publish(announcement, actor, now=None):
    """發布草稿，替對象角色每位啟用中的帳號建一則站內通知；回傳通知數。"""
    if announcement.status != "draft":
        raise ValueError("只有草稿可以發布")
    # 12-02 夜間走查：內容空白也能發布，通知 380 人。草稿可以先空著，發布前一定要有內容
    if not (announcement.body or "").strip():
        raise ValueError("公告內容是空的，填好內容再發布。")
    check_lengths(announcement.title or "", announcement.body or "")
    announcement.status = "published"
    announcement.published_by, announcement.published_at = actor.id, now or _now()
    roles = [role for role in READER_ROLES if role in announcement.audience_roles]
    recipients = User.query.filter(User.role.in_(roles), User.is_active.is_(True)).all()
    for user in recipients:
        db.session.add(Notification(recipient_id=user.id, message=f"{prefix(announcement)}：{announcement.title}"[:255],
                                    link=announcement_url(announcement)))
    _log(actor, "announcement.publish", announcement, recipients=len(recipients))
    db.session.commit()
    return len(recipients)


# 下架已發布的公告（保留紀錄，不刪除）
# 讀寫的資料表：操作稽核紀錄、通知
# 功能 A-33、F-03｜共用程式
def withdraw(announcement, actor, now=None):
    if announcement.status != "published":
        raise ValueError("只有已發布的公告可以下架")
    announcement.status = "withdrawn"
    announcement.withdrawn_by, announcement.withdrawn_at = actor.id, now or _now()
    # 12-02 走查第 35 項：下架後站內通知還連到公告，點了 404。把這則公告產生的通知（發布、導師提醒）
    # 拿掉連結、標成「已下架」並設為已讀；通知本身保留（不刪資料）。
    for note in Notification.query.filter_by(link=announcement_url(announcement)).all():
        note.link = None
        if not note.message.startswith("（已下架）"):
            note.message = f"（已下架）{note.message}"[:255]
        if note.read_at is None:
            note.read_at = announcement.withdrawn_at
    _log(actor, "announcement.withdraw", announcement)
    db.session.commit()


# ---- 閱讀端 ----

# 列出這位使用者看得到的已發布公告
# 讀寫的資料表：公告
# 功能 C-03｜共用程式
def visible_for(user):
    if user.role not in READER_ROLES:
        return []
    rows = Announcement.query.filter(Announcement.status == "published", Announcement.kind != SYSTEM).order_by(
        Announcement.published_at.desc(), Announcement.id.desc()).all()
    return [row for row in rows if user.role in row.audience_roles]


# 讀寫的資料表：公告
# 功能 C-19｜共用程式
def public_list(limit=None):
    """首頁用：已發布、勾了「公開在首頁」的公告，新的在前。"""
    rows = [row for row in Announcement.query.filter_by(status="published").order_by(
        Announcement.published_at.desc(), Announcement.id.desc()).all() if PUBLIC in row.audience_roles]
    return rows[:limit] if limit else rows


# 公告是否已發布、可以公開看
# 功能 C-05｜共用程式
def is_public(announcement):
    return announcement is not None and announcement.status == "published" and PUBLIC in announcement.audience_roles


# 這位使用者能不能看這則公告
# 功能 C-04｜共用程式
def can_read(user, announcement):
    return (announcement is not None and announcement.kind != SYSTEM and announcement.status == "published"
            and user.role in announcement.audience_roles)


# 讀寫的資料表：公告
# 功能 C-07、S-50、S-51｜共用程式
def calendar_events(user):
    """有日期、已發布、對象包含這個角色的公告 → 行事曆項目（下架的自然消失）。"""
    from datetime import time, timedelta
    if user.role not in READER_ROLES:
        return []
    rows = (Announcement.query.filter(Announcement.status == "published", Announcement.event_start.isnot(None))
            .order_by(Announcement.event_start, Announcement.id).all())
    events = []
    for row in rows:
        if user.role not in row.audience_roles:
            continue
        last = row.event_end or row.event_start
        events.append({
            "uid": f"notice-{row.id}", "name": f"{prefix(row)}：{row.title}",
            "start": datetime.combine(row.event_start, time.min),
            "end": datetime.combine(last + timedelta(days=1), time.min), "all_day": True,
            "description": (row.body or "")[:300], "url": announcement_url(row), "link_label": "看公告", "category": "notice",
        })
    return events


# 找出這位使用者還沒讀過的公告
# 讀寫的資料表：公告已讀紀錄
# 功能 C-03｜共用程式
def unread_ids(user, announcements):
    ids = [row.id for row in announcements]
    if not ids:
        return set()
    read = {row.announcement_id for row in AnnouncementRead.query.filter(
        AnnouncementRead.user_id == user.id, AnnouncementRead.announcement_id.in_(ids))}
    return set(ids) - read


# 記錄使用者已讀這則公告
# 讀寫的資料表：公告已讀紀錄、通知
# 功能 C-04｜共用程式
def mark_read(announcement, user, now=None):
    now = now or _now()
    if not AnnouncementRead.query.filter_by(announcement_id=announcement.id, user_id=user.id).first():
        db.session.add(AnnouncementRead(announcement_id=announcement.id, user_id=user.id, read_at=now))
    for note in Notification.query.filter_by(recipient_id=user.id, link=announcement_url(announcement), read_at=None):
        note.read_at = now
    db.session.commit()


# 讀寫的資料表：招生時程
# 功能 A-33、C-04、C-05、F-03｜共用程式
def key_dates(announcement):
    """公告對應管道、學年度的重要日期（即時讀已核准日程）；手動公告沒有。"""
    if not announcement.channel or announcement.admission_year is None:
        return []
    events = load_schedule().get((announcement.channel, announcement.admission_year), [])
    return [{"name": event["name"], "start": event["start"], "end": event["end"], "span": _span(event["start"], event["end"]),
             "is_send_review": SEND_REVIEW_KEYWORD in event["name"]} for event in events]


# 讀寫的資料表：招生時程、公告
def send_review_deadline(today=None):
    """最新一則已發布二技公告的寄送備審截止日；沒有公告或已過截止回傳 None。"""
    today = today or _today()
    latest = (Announcement.query.filter(Announcement.status == "published", Announcement.channel.isnot(None),
                                        Announcement.admission_year.isnot(None))
              .order_by(Announcement.published_at.desc(), Announcement.id.desc()).first())
    if latest is None:
        return None
    item = next((row for row in key_dates(latest) if row["is_send_review"]), None)
    if item is None:
        return {"announcement": latest, "deadline": None, "label": NOT_STATED}
    deadline = item["end"] or item["start"]
    if deadline.date() < today:
        return None
    return {"announcement": latest, "deadline": deadline, "label": _md(deadline)}


# ---- 導師 ----

# 讀寫的資料表：導師班級關係、學生基本資料、學生升學目標、使用者帳號、使用者身分組
# 功能 C-04｜共用程式
def teacher_targets(teacher, today=None):
    """導師自己班上四、五年級的學生（10-10 使用者決定），附目標校系數。"""
    today = today or _today()
    rows = []
    for student in students_for_teacher(teacher):
        grade = current_grade(student.student_profile.admission_year, today)
        if grade in (4, 5):
            rows.append({"student": student, "grade": grade,
                         "target_count": StudentTarget.query.filter_by(student_id=student.id, is_favorite=False).count()})
    return rows


# 功能 C-04｜共用程式
class AlreadyReminded(ValueError):
    """同一則公告 3 天內已提醒過；畫面上用一般訊息說明，不是錯誤頁。"""


# 導師按「提醒」：發站內通知給自己班上需要看這則公告的學生
# 讀寫的資料表：操作稽核紀錄、導師班級關係、通知、學生基本資料、學生升學目標、使用者帳號、使用者身分組
# 功能 C-04｜共用程式
def remind_students(announcement, teacher, today=None):
    rows = teacher_targets(teacher, today)
    if not rows:
        raise ValueError("目前沒有您帶的四、五年級學生")
    message = f"{with_title(teacher.display_name)}提醒你看二技公告：{announcement.title}"[:255]
    # 12-02 第二輪防呆（N6）：連按兩次學生收到兩則。同一則公告、同一位學生 3 天內只提醒一次（比照校系提醒）
    from datetime import timedelta
    from app.models.graduation_case import utcnow
    since = utcnow() - timedelta(days=3)
    link = announcement_url(announcement)
    reminded = {row.recipient_id for row in Notification.query.filter(
        Notification.link == link, Notification.message == message, Notification.created_at >= since).all()}
    fresh = [row for row in rows if row["student"].id not in reminded]
    if not fresh:
        raise AlreadyReminded("3 天內已經提醒過這些學生，不重複發送。")
    for row in fresh:
        db.session.add(Notification(recipient_id=row["student"].id, message=message, link=link))
    _log(teacher, "announcement.remind", announcement, student_ids=[row["student"].id for row in fresh])
    db.session.commit()
    return len(fresh)


# 讀寫的資料表：招生時程、公告、公告已讀紀錄
def home_summary(user):
    """首頁用：最新一則看得到的公告、是否未讀；科辦另附寄送備審截止資訊。

    科辦首頁的截止卡與公告列都會用到，同一次請求只查一次（存在 flask.g）。"""
    from flask import g, has_request_context
    key = ("announcement_home", user.id)
    cache = g.setdefault("_announcement_home", {}) if has_request_context() else {}
    if key not in cache:
        rows = visible_for(user)
        latest = rows[0] if rows else None
        cache[key] = {"latest": latest, "unread": bool(latest and unread_ids(user, [latest])),
                      "deadline": send_review_deadline() if user.role == "staff" else None}
    return cache[key]
