"""回報問題（2026-12-01 使用者：學弟妹在用系統，遇到 bug 可以從這裡發信給專題小組）。

- 入口：每頁頂端列鈴鐺旁的信封按鈕（學生、導師、科辦、管理員都有）。
- 存哪裡：操作紀錄（audit_logs）action=feedback.report，不新增資料表、不用資料庫遷移；操作紀錄本來就完整保留不能刪。
  處理狀態另寫 feedback.status 紀錄（不改原本那筆）。
- 通知：每位系統管理員收到站內通知（點了打開「使用者回報」頁）。
- 寄信（使用者 12-01：寄給管理員處理）：寄到每位系統管理員帳號上的信箱，另外可在 .env 設 FEEDBACK_EMAIL
  加專題小組信箱（逗號分開）。SMTP 設好才真的寄；展示站沒設 SMTP 時只記錄（email_notify.deliver 回 logged）。
  信裡有回報內容、頁面網址、帳號角色與帳號，**不放成績、自傳等資料**。
- 防洗版：同一個人一天最多 10 則。
"""
from datetime import datetime, timedelta, timezone

from flask import current_app

from app.extensions import db
from app.models import AuditLog, Notification, User
from app.services import audit_service

ACTION = "feedback.report"
STATUS_ACTION = "feedback.status"
CATEGORIES = ("畫面跑掉或看不清楚", "按了沒反應或出現錯誤", "看不懂怎麼操作", "資料不對", "建議", "其他")
STATUSES = ("待處理", "處理中", "已修好", "不處理")
DAILY_LIMIT = 10
TEXT_LIMIT = 1000
ROLE_NAMES = {"student": "學生", "teacher": "導師", "staff": "科辦", "admin": "系統管理員"}


class FeedbackError(ValueError):
    pass


def recipients():
    """收信人：每位系統管理員自己的信箱（帳號有填信箱的）＋ .env FEEDBACK_EMAIL 額外信箱，重複的只寄一次。"""
    raw = current_app.config.get("FEEDBACK_EMAIL") or ""
    extra = [item.strip() for item in raw.replace("；", ",").replace(";", ",").split(",") if "@" in item]
    admins = [u.email.strip() for u in User.query.filter_by(role="admin", is_active=True).order_by(User.id).all()
              if u.email and "@" in u.email]
    seen, result = set(), []
    for mail in admins + extra:
        if mail.lower() not in seen:
            seen.add(mail.lower())
            result.append(mail)
    return result


def _today_count(user):
    since = datetime.now(timezone.utc) - timedelta(days=1)
    return AuditLog.query.filter(AuditLog.user_id == user.id, AuditLog.action == ACTION,
                                 AuditLog.created_at >= since.replace(tzinfo=None)).count()


def submit(user, category, text, page="", width=None, agent=""):
    """存一則回報、通知管理員、寄信給專題小組；回傳 (紀錄編號, 寄信結果 sent／logged／failed／none)。"""
    text = (text or "").strip()
    if category not in CATEGORIES:
        raise FeedbackError("請選一個問題類型。")
    if not text:
        raise FeedbackError("請寫一下發生了什麼事。")
    if _today_count(user) >= DAILY_LIMIT:
        raise FeedbackError(f"今天已經回報 {DAILY_LIMIT} 則了，謝謝你！明天再試，或直接告訴專題小組。")
    page = (page or "")[:300] if (page or "").startswith("/") else ""
    detail = {"category": category, "text": text[:TEXT_LIMIT], "page": page, "width": width,
              "agent": (agent or "")[:200], "role": user.role}
    audit_service.record(user, ACTION, "feedback", None, detail)
    db.session.flush()
    row = AuditLog.query.filter_by(user_id=user.id, action=ACTION).order_by(AuditLog.id.desc()).first()
    for admin in User.query.filter_by(role="admin", is_active=True).all():
        db.session.add(Notification(recipient_id=admin.id, message=f"使用者回報：{category}"[:255],
                                    notify_key=f"feedback:{row.id}", link="/admin/feedback"))
    db.session.commit()
    result = "none"
    targets = recipients()
    if targets:
        from app.services import email_notify
        body = "\n".join([
            "資管科智慧學習歷程系統收到一則使用者回報：", "",
            f"編號：F-{row.id}", f"類型：{category}",
            f"回報人：{ROLE_NAMES.get(user.role, user.role)}（帳號 {user.username}）",
            f"頁面：{email_notify.site_url().rstrip('/')}{page}" if page else "頁面：（沒有帶到）",
            f"螢幕寬度：{width or '不明'}", "", "內容：", detail["text"], "",
            "到系統管理員「使用者回報」頁可以看全部回報並標記處理狀態。",
        ])
        results = [email_notify.deliver(to, f"【學習歷程系統】使用者回報 F-{row.id}：{category}", body, user_id=user.id)
                   for to in targets]
        result = "sent" if "sent" in results else ("failed" if "failed" in results else "logged")
    return row.id, result


def _latest_status():
    status = {}
    for log in AuditLog.query.filter_by(action=STATUS_ACTION).order_by(AuditLog.id).all():
        status[log.target_id] = (log.detail_json or {}).get("status", STATUSES[0])
    return status


def all_reports():
    status = _latest_status()
    rows = AuditLog.query.filter_by(action=ACTION).order_by(AuditLog.id.desc()).all()
    users = {u.id: u for u in User.query.filter(User.id.in_({r.user_id for r in rows if r.user_id})).all()} if rows else {}
    return [{"id": r.id, "at": r.created_at, "user": users.get(r.user_id), "status": status.get(r.id, STATUSES[0]),
             **(r.detail_json or {})} for r in rows]


def mine(user, limit=5):
    status = _latest_status()
    rows = AuditLog.query.filter_by(action=ACTION, user_id=user.id).order_by(AuditLog.id.desc()).limit(limit).all()
    return [{"id": r.id, "at": r.created_at, "status": status.get(r.id, STATUSES[0]), **(r.detail_json or {})} for r in rows]


def set_status(report_id, status, admin):
    if status not in STATUSES or not AuditLog.query.filter_by(id=report_id, action=ACTION).first():
        return False
    audit_service.record(admin, STATUS_ACTION, "feedback", report_id, {"status": status}, commit=True)
    return True
