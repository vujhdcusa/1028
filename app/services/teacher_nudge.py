"""導師催辦：從「班上誰需要關心」對預警學生發站內提醒。

- 只能對預警目前成立的原因發，範本固定、導師可加一句話（80 字內）。
- 同一位學生同一原因 WINDOW_DAYS 天內只發一次，避免連續轟炸。
- 提醒內容不帶缺曠節數等明細，只請學生去處理或找導師。
- 每次發送留一筆操作紀錄 teacher.nudge。本檔不呼叫任何 AI。
"""

from datetime import datetime, timedelta, timezone

from flask import url_for

from app.services.teacher_names import with_title
from app.extensions import db
from app.models import Notification
from app.services import audit_service, teacher_attention

WINDOW_DAYS = 3
NOTE_MAX = 80

# 每個預警原因：可選範本（第一個是預設）與學生點開後要去的頁面（站內路由名稱）
TEMPLATES = {
    "missing": {
        "endpoint": "student.my_files",
        "choices": {
            "default": "你的學習歷程還有類別沒有已確認的資料，請到「我的檔案」補上並確認。",
            "soft": "有空時看一下「我的檔案」，還有一些資料類別等你補齊，不懂的地方可以來問我。",
        },
    },
    "credit": {
        "endpoint": "student.graduation_check",
        "choices": {
            "default": "你的畢業學分還有缺口，請看「畢業檢核」，想一起規劃補修請來找我。",
            "soft": "我想跟你聊聊學分的安排，先看看「畢業檢核」的缺口再來找我。",
        },
    },
    "absence": {
        "endpoint": "main.student_dashboard",
        "choices": {
            "default": "最近的出缺勤狀況想關心你一下，方便時請來找我聊聊。",
            "soft": "有空來辦公室坐坐，我想聽聽你最近的狀況。",
        },
    },
    "inactive": {
        "endpoint": "main.student_dashboard",
        "choices": {
            "default": "好一陣子沒看到你登入了，回來看看你的學習歷程進度吧。",
            "soft": "好一陣子沒看到你更新了，有空回來整理一下學習歷程，卡住的地方可以問我。",
        },
    },
    "returned_unchanged": {
        "endpoint": "student.autobiography",
        "choices": {
            "default": "我退回的自傳還沒有新版本，請依意見修改後再存新版。",
            "soft": "自傳修改遇到困難嗎？可以來找我討論，再存新版就好。",
        },
    },
}


# 功能 T-12｜共用程式
class NudgeError(ValueError):
    """請求不合法（原因、範本或字數不對，或學生目前沒有這項預警）。"""


def _key_prefix(flag):
    return f"nudge:{flag}:"


def _naive(value):
    return value.replace(tzinfo=None) if value is not None and value.tzinfo else value


# 讀寫的資料表：通知
# 功能 T-02、T-04、T-12｜共用程式
def recent(student_id, flag, now=None):
    """WINDOW_DAYS 天內同一學生同一原因最近一則提醒；沒有則回傳 None。"""
    now = _naive(now or datetime.now(timezone.utc))
    since = now - timedelta(days=WINDOW_DAYS)
    return (Notification.query
            .filter(Notification.recipient_id == student_id,
                    Notification.notify_key.like(_key_prefix(flag) + "%"),
                    Notification.created_at >= since)
            .order_by(Notification.id.desc()).first())


# 讀寫的資料表：通知
# 功能 T-02、T-04｜共用程式
def nudged_map(students):
    """{student_id: {flag: 最近一則提醒}}，供導師首頁標示「已提醒」與學生是否已讀（read_at；學生點開或按關閉都算）。"""
    result = {}
    for student in students:
        for flag in TEMPLATES:
            note = recent(student.id, flag)
            if note:
                result.setdefault(student.id, {})[flag] = note
    return result


# 讀寫的資料表：缺曠學期合計、操作稽核紀錄、證照成果、課程規劃版本、課程與成績紀錄、學習歷程產出、通知、備審審查紀錄……
# 功能 T-12｜共用程式
def send(teacher, student, flag, template="default", note=""):
    """發出一則提醒。回傳 (通知, 是否新發)；視窗內已發過就回傳舊通知與 False。"""
    spec = TEMPLATES.get(flag)
    if spec is None or template not in spec["choices"]:
        raise NudgeError("提醒的原因或範本不正確。")
    note = (note or "").strip()
    if len(note) > NOTE_MAX:
        raise NudgeError(f"補充的話請寫 {NOTE_MAX} 字以內。")
    if not any(f["key"] == flag for row in teacher_attention.build([student]) for f in row["flags"]):
        raise NudgeError("這位學生目前沒有這項預警，不需要提醒。")
    existing = recent(student.id, flag)
    if existing:
        return existing, False
    body = spec["choices"][template] + (f"　導師補充：{note}" if note else "")
    notification = Notification(
        recipient_id=student.id,
        message=f"{with_title(teacher.display_name)}提醒：{body}"[:255],
        notify_key=f"{_key_prefix(flag)}{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S%f')}",
        link=url_for(spec["endpoint"]),
    )
    db.session.add(notification)
    db.session.flush()
    audit_service.record(teacher, "teacher.nudge", "notification", notification.id,
                         detail={"student_id": student.id, "flag": flag, "template": template,
                                 "has_note": bool(note)})
    db.session.commit()
    return notification, True


# 讀寫的資料表：通知
# 功能 S-12｜共用程式
def unread_for_student(student, limit=3):
    """學生首頁置頂：還沒讀的導師提醒。"""
    return (Notification.query
            .filter(Notification.recipient_id == student.id, Notification.read_at.is_(None),
                    Notification.notify_key.like("nudge:%"))
            .order_by(Notification.id.desc()).limit(limit).all())
