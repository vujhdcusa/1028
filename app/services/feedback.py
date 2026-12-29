"""回報問題（2026-12-01 使用者：學弟妹在用系統，遇到 bug 可以從這裡發信給專題小組）。

- 入口：每頁頂端列鈴鐺旁的信封按鈕（學生、導師、科辦、管理員都有）。
- 存哪裡：操作紀錄（audit_logs）action=feedback.report，不新增資料表、不用資料庫遷移；操作紀錄本來就完整保留不能刪。
  處理狀態另寫 feedback.status 紀錄（不改原本那筆）。
- 通知：每位系統管理員收到站內通知（點了打開「使用者回報」頁）。
- 寄信（使用者 12-01：寄給管理員處理）：寄到每位系統管理員帳號上的信箱，另外可在 .env 設 FEEDBACK_EMAIL
  加專題小組信箱（逗號分開）。SMTP 設好才真的寄；展示站沒設 SMTP 時只記錄（email_notify.deliver 回 logged）。
  信裡有回報內容、頁面網址、帳號角色與帳號，**不放成績、自傳等資料**。
- 則數上限：2026-12-24 使用者決定拿掉一天 10 則的上限；要再打開就在 .env 設 FEEDBACK_DAILY_LIMIT=10（0 代表不限）。
- 重開不會不見（12-02 使用者：公開站每次重開都重建示範資料庫，回報跟著消失）：每則回報與處理狀態另外
  逐行寫進 instance/feedback_reports.jsonl（可用 FEEDBACK_LOG_PATH 改位置；測試沒指定就不寫），
  展示站重建資料庫後由 scripts/run_demo.py 呼叫 restore_from_file() 補回來。檔案只放回報內容與帳號，不放成績、自傳。
"""
import json
import os
import uuid
from datetime import datetime, timedelta, timezone

from flask import current_app

from app.extensions import db
from app.models import AuditLog, Notification, User
from app.services import audit_service

ACTION = "feedback.report"
STATUS_ACTION = "feedback.status"
CATEGORIES = ("畫面跑掉或看不清楚", "按了沒反應或出現錯誤", "看不懂怎麼操作", "資料不對", "建議", "其他")
STATUSES = ("待處理", "處理中", "已修好", "不處理")
TEXT_LIMIT = 1000
ROLE_NAMES = {"student": "學生", "teacher": "導師", "staff": "科辦", "admin": "系統管理員"}


# 意見回饋內容不合格的錯誤
# 功能 C-12｜共用程式
class FeedbackError(ValueError):
    pass


# 讀寫的資料表：使用者帳號
# 功能 A-34、C-12｜共用程式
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


# 功能 A-34、C-12｜共用程式
def log_path():
    """回報另存的檔案位置；測試沒有指定 FEEDBACK_LOG_PATH 時回 None（不寫檔）。"""
    configured = current_app.config.get("FEEDBACK_LOG_PATH")
    if configured:
        return configured
    if current_app.config.get("TESTING"):
        return None
    return os.path.join(current_app.instance_path, "feedback_reports.jsonl")


def _append(entry):
    path = log_path()
    if not path:
        return
    try:
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        with open(path, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except OSError:
        current_app.logger.exception("回報另存檔案失敗（資料庫裡仍有這則）")


def _read_log():
    path = log_path()
    if not path or not os.path.isfile(path):
        return []
    entries = []
    with open(path, encoding="utf-8") as handle:
        for line in handle:
            try:
                entries.append(json.loads(line))
            except ValueError:
                continue
    return entries


def _now_text():
    return datetime.now(timezone.utc).replace(tzinfo=None).isoformat()


def _today_count(user):
    since = datetime.now(timezone.utc) - timedelta(days=1)
    return AuditLog.query.filter(AuditLog.user_id == user.id, AuditLog.action == ACTION,
                                 AuditLog.created_at >= since.replace(tzinfo=None)).count()


# 讀寫的資料表：操作稽核紀錄、通知、使用者帳號
# 功能 C-12｜共用程式
def submit(user, category, text, page="", width=None, agent=""):
    """存一則回報、通知管理員、寄信給專題小組；回傳 (紀錄編號, 寄信結果 sent／logged／failed／none)。"""
    text = (text or "").strip()
    if category not in CATEGORIES:
        raise FeedbackError("請選一個問題類型。")
    if not text:
        raise FeedbackError("請寫一下發生了什麼事。")
    limit = int(current_app.config.get("FEEDBACK_DAILY_LIMIT") or 0)
    if limit > 0 and _today_count(user) >= limit:
        raise FeedbackError(f"今天已經回報 {limit} 則了，謝謝你！明天再試，或直接告訴專題小組。")
    page = (page or "")[:300] if (page or "").startswith("/") else ""
    detail = {"category": category, "text": text[:TEXT_LIMIT], "page": page, "width": width,
              "agent": (agent or "")[:200], "role": user.role, "key": uuid.uuid4().hex}
    audit_service.record(user, ACTION, "feedback", None, detail)
    db.session.flush()
    row = AuditLog.query.filter_by(user_id=user.id, action=ACTION).order_by(AuditLog.id.desc()).first()
    _notify_admins(row.id, category)
    db.session.commit()
    _append({"type": "report", "at": _now_text(), "username": user.username, **detail})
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


# 列出全部意見回饋（管理員看）
# 讀寫的資料表：操作稽核紀錄、使用者帳號
# 功能 A-34｜共用程式
def all_reports():
    status = _latest_status()
    rows = AuditLog.query.filter_by(action=ACTION).order_by(AuditLog.id.desc()).all()
    users = {u.id: u for u in User.query.filter(User.id.in_({r.user_id for r in rows if r.user_id})).all()} if rows else {}
    return [{"id": r.id, "at": r.created_at, "user": users.get(r.user_id), "status": status.get(r.id, STATUSES[0]),
             **(r.detail_json or {})} for r in rows]


# 列出自己送出的意見回饋
# 讀寫的資料表：操作稽核紀錄
# 功能 C-12｜共用程式
def mine(user, limit=5):
    status = _latest_status()
    rows = AuditLog.query.filter_by(action=ACTION, user_id=user.id).order_by(AuditLog.id.desc()).limit(limit).all()
    return [{"id": r.id, "at": r.created_at, "status": status.get(r.id, STATUSES[0]), **(r.detail_json or {})} for r in rows]


# 管理員更新意見回饋的處理狀態
# 讀寫的資料表：操作稽核紀錄
# 功能 A-34｜共用程式
def set_status(report_id, status, admin):
    if status not in STATUSES or not AuditLog.query.filter_by(id=report_id, action=ACTION).first():
        return False
    report = AuditLog.query.filter_by(id=report_id, action=ACTION).first()
    audit_service.record(admin, STATUS_ACTION, "feedback", report_id, {"status": status}, commit=True)
    key = (report.detail_json or {}).get("key")
    if key:
        _append({"type": "status", "at": _now_text(), "key": key, "status": status, "username": admin.username})
    return True


def _notify_admins(report_id, category):
    for admin in User.query.filter_by(role="admin", is_active=True).all():
        db.session.add(Notification(recipient_id=admin.id, message=f"使用者回報：{category}"[:255],
                                    notify_key=f"feedback:{report_id}", link="/admin/feedback"))


# 讀寫的資料表：操作稽核紀錄
# 功能 A-36｜共用程式
def unhandled_count():
    """還沒處理（待處理）的回報數，給管理員總覽的待辦卡。"""
    status = _latest_status()
    return sum(1 for (report_id,) in db.session.query(AuditLog.id).filter_by(action=ACTION).all()
               if status.get(report_id, STATUSES[0]) == STATUSES[0])


# 讀寫的資料表：操作稽核紀錄、通知、使用者帳號
def restore_from_file():
    """展示站重建資料庫後，把檔案裡的回報與處理狀態補回來；已經在資料庫的（同一個 key）跳過。回傳補回幾則。"""
    entries = _read_log()
    if not entries:
        return 0
    have = {(r.detail_json or {}).get("key"): r.id for r in AuditLog.query.filter_by(action=ACTION).all()}
    users = {u.username: u for u in User.query.all()}
    restored = 0
    for entry in entries:
        if entry.get("type") != "report" or not entry.get("key") or entry["key"] in have:
            continue
        user = users.get(entry.get("username"))
        detail = {k: entry.get(k) for k in ("category", "text", "page", "width", "agent", "role", "key")}
        if not user:
            detail["username"] = entry.get("username")  # 帳號在新資料庫不存在時，至少留下原本的帳號名稱
        row = AuditLog(user_id=user.id if user else None, action=ACTION, target_type="feedback", detail_json=detail)
        try:
            row.created_at = datetime.fromisoformat(entry["at"])
        except (KeyError, TypeError, ValueError):
            pass
        db.session.add(row)
        db.session.flush()
        have[entry["key"]] = row.id
        restored += 1
    latest = {}
    for entry in entries:
        if entry.get("type") == "status" and entry.get("key") in have and entry.get("status") in STATUSES:
            latest[entry["key"]] = entry
    current = _latest_status()
    for key, entry in latest.items():
        if current.get(have[key], STATUSES[0]) != entry["status"]:
            admin = users.get(entry.get("username"))
            db.session.add(AuditLog(user_id=admin.id if admin else None, action=STATUS_ACTION, target_type="feedback",
                                    target_id=have[key], detail_json={"status": entry["status"]}))
    db.session.flush()
    # 還在待處理、資料庫裡沒有通知的，再通知管理員一次
    status = _latest_status()
    notified = {n.notify_key for n in Notification.query.filter(Notification.notify_key.like("feedback:%")).all()}
    for key, report_id in have.items():
        if status.get(report_id, STATUSES[0]) == STATUSES[0] and f"feedback:{report_id}" not in notified:
            category = (db.session.get(AuditLog, report_id).detail_json or {}).get("category", "")
            _notify_admins(report_id, category)
    db.session.commit()
    return restored
