"""忘記密碼：用信箱驗證碼自己重設（使用者 2026-12-02 定案）。

流程：輸入帳號 → 6 位數驗證碼寄到學校信箱（沒有學校信箱就直接寄已驗證的備用信箱）→
收不到可改寄到「已驗證的」備用信箱（users.backup_email_verified_at 不是空的才算）→
輸入驗證碼 → 設新密碼（規則和「修改密碼」共用 password_policy.check）→
密碼雜湊一換，其他已登入的裝置下一次開頁面就被登出（password_policy.fingerprint）→
寄「密碼已變更」通知到學校信箱與已驗證的備用信箱。

安全規則：
- 驗證碼 10 分鐘有效、只能用一次；同一組輸錯 5 次作廢；同一帳號 60 秒內不能重寄、1 小時最多寄 5 次。
- 12-03 使用者改定：系統裡沒有的帳號（或已停用）第一步就說「系統裡沒有這個帳號的資料」，不再往下走；
  沒有驗證過備用信箱的帳號按「改寄到備用信箱」也直接說明。（12-02 原本一律說「如果帳號正確…」不透露帳號存不存在）
- 帳號存在時，不論是不是管理員、有沒有信箱，畫面仍說「如果帳號正確，驗證碼已寄到…」；頻率限制同時用瀏覽器的 session 計算。
- 管理員（role == "admin"）不開放：畫面一樣，但不寄碼，只記一筆操作紀錄。
- 資料庫只存 salt＋HMAC-SHA256（鑰匙是 SECRET_KEY），比對用 hmac.compare_digest（固定時間）。
- 操作紀錄、記錄檔都不寫驗證碼、密碼、信箱，也不寫訪客打的帳號（可能是打錯格的密碼）。

寄信：
- PASSWORD_RESET_DEMO_OUTBOX=1（展示模式）：不寄，寫成檔案到 instance/password_reset_outbox/。
  **公開站不能開**：run_public_demo.py 強制關閉；FLASK_ENV=production 也一律當作關閉。
- 展示站（有 DEMO_ACCOUNTS）預設不真的寄，除非 PASSWORD_RESET_REAL_MAIL_ON_DEMO=1（展示資料庫的老師信箱是真的）。
- 其他情況用 email_notify.deliver（讀 MAIL_SMTP_*；沒設定或測試中只記錄不寄）。
"""
import hashlib
import hmac
import logging
import re
import secrets
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from flask import current_app, session

from app.extensions import db
from app.models import PasswordResetCode, User
from app.services import audit_service, email_notify, password_policy

logger = logging.getLogger(__name__)

CODE_MINUTES = 10
MAX_ATTEMPTS = 5
RESEND_SECONDS = 60
HOURLY_LIMIT = 5
SET_PASSWORD_MINUTES = 10  # 驗證碼對了之後，要在幾分鐘內設好新密碼
SESSION_KEY = "password_reset"
STUDENT_DOMAIN = "stu.ukn.edu.tw"
STAFF_DOMAIN = "ukn.edu.tw"

CODE_SUBJECT = "【資管科學習歷程】忘記密碼驗證碼"
NOTICE_SUBJECT = "【資管科學習歷程】你的密碼已變更"

# 回傳給路由的結果代碼
OK = "ok"
TOO_SOON = "too_soon"
HOURLY = "hourly_limit"
WRONG = "wrong"
LOCKED = "too_many"
START_OVER = "start_over"


def _now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


# ---------- 信箱 ----------

# 功能 C-31、C-32、C-33｜共用程式
def mask(address):
    """s1234@x.tw → s***4@x.tw；帳號部分只有 1～2 個字時只露第一個字。"""
    local, _, domain = (address or "").partition("@")
    if not local:
        return ""
    shown = local[0] + "***" + (local[-1] if len(local) > 2 else "")
    return f"{shown}@{domain}" if domain else shown


# 功能 C-31、C-32、C-33、C-34｜共用程式
def school_address(user):
    return (user.email or "").strip() if user else ""


# 功能 C-31、C-32、C-33、C-34｜共用程式
def backup_address(user):
    """只有驗證過的備用信箱才算。"""
    if user and user.backup_email and user.backup_email_verified_at:
        return user.backup_email.strip()
    return ""


# 功能 C-31、C-32、C-33｜共用程式
def shown_school_mask(username, user):
    """畫面上顯示的學校信箱（遮住一部分）。

    帳號存在、不是管理員、有學校信箱：遮住真的信箱。其他情況（不存在、管理員、沒有學校信箱）
    用帳號推出學校信箱的格式遮住，畫面和一般帳號一樣，不洩漏帳號存不存在。
    """
    real = school_address(user) if user and user.role != "admin" else ""
    if real:
        return mask(real)
    domain = STUDENT_DOMAIN if re.fullmatch(r"\d{9}", username or "") else STAFF_DOMAIN
    return mask(f"{(username or 'x').lower()}@{domain}")


# 讀寫的資料表：使用者帳號
# 功能 C-31、C-32、C-33、C-34｜共用程式
def find_user(username):
    username = (username or "").strip()
    if not username or len(username) > 100:
        return None
    user = User.query.filter_by(username=username).first()
    return user if user and user.is_active else None


# ---------- 雜湊 ----------

def _hash(salt, code):
    key = (current_app.config.get("SECRET_KEY") or "").encode()
    return hmac.new(key, f"{salt}:{code}".encode(), hashlib.sha256).hexdigest()


def _matches(row, code):
    return hmac.compare_digest(row.code_hash, _hash(row.salt, code))


# ---------- 這次流程存在 session 的狀態（不放驗證碼） ----------

# 讀出忘記密碼流程目前的狀態
# 功能 C-31、C-32、C-33、C-34｜共用程式
def state():
    return session.get(SESSION_KEY) or None


def _save(data):
    session[SESSION_KEY] = data
    session.modified = True


# 清除忘記密碼流程的狀態
# 功能 C-31、C-34｜共用程式
def clear():
    session.pop(SESSION_KEY, None)


def _recent_db_times(user):
    if user is None or user.role == "admin":
        return []
    since = _now() - timedelta(hours=1)
    rows = PasswordResetCode.query.filter(PasswordResetCode.user_id == user.id,
                                          PasswordResetCode.created_at >= since).all()
    now = _now()
    return [time.time() - (now - row.created_at).total_seconds() for row in rows]


def _active_code(user):
    if user is None or user.role == "admin":
        return None
    return (PasswordResetCode.query
            .filter_by(user_id=user.id, used_at=None, revoked_at=None)
            .order_by(PasswordResetCode.id.desc()).first())


def _revoke_open_codes(user):
    now = _now()
    for row in PasswordResetCode.query.filter_by(user_id=user.id, used_at=None, revoked_at=None):
        row.revoked_at = now


# ---------- 寄信 ----------

# 功能 C-31、C-32、C-33、C-34｜共用程式
def outbox_enabled():
    cfg = current_app.config
    if (cfg.get("FLASK_ENV") or "").lower() == "production":
        return False
    return bool(cfg.get("PASSWORD_RESET_DEMO_OUTBOX"))


# 功能 C-31、C-32、C-33、C-34｜共用程式
def outbox_dir():
    custom = current_app.config.get("PASSWORD_RESET_OUTBOX_DIR")
    return Path(custom) if custom else Path(current_app.instance_path) / "password_reset_outbox"


def _write_outbox(user, address, subject, body, kind):
    folder = outbox_dir()
    folder.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    path = folder / f"{stamp}_user{user.id}_{kind}.txt"
    path.write_text(f"收件人：{address}\n主旨：{subject}\n\n{body}", encoding="utf-8")
    logger.info("[忘記密碼展示模式] 信件寫成檔案，沒有寄出：%s", path.name)
    return "outbox"


def _deliver(user, address, subject, body, kind):
    if outbox_enabled():
        return _write_outbox(user, address, subject, body, kind)
    if current_app.config.get("DEMO_ACCOUNTS") and not current_app.config.get("PASSWORD_RESET_REAL_MAIL_ON_DEMO"):
        logger.info("[忘記密碼] 展示站不真的寄信（使用者 %s，%s）", user.id, kind)
        return "logged"
    return email_notify.deliver(address, subject, body, user_id=user.id)


# 功能 C-31、C-32、C-33｜共用程式
def code_body(code):
    return (f"您好：\n\n你的忘記密碼驗證碼是：{code}\n\n"
            f"驗證碼 {CODE_MINUTES} 分鐘內有效，只能使用一次，請不要告訴任何人。\n"
            "如果不是你本人申請，請忽略這封信，你的密碼不會改變。\n\n"
            "這封信由資管科智慧學習歷程系統自動寄出，請勿直接回覆。\n")


# 功能 C-34｜共用程式
def notice_body():
    when = datetime.now().strftime("%Y-%m-%d %H:%M")
    return ("您好：\n\n"
            f"你的帳號在 {when} 用「忘記密碼」重設了密碼，其他已登入的裝置都已登出。\n"
            "如果是你本人操作，不用做任何事。\n"
            "如果不是你本人，請立刻聯絡系統管理員。\n\n"
            "這封信由資管科智慧學習歷程系統自動寄出，請勿直接回覆。\n")


# ---------- 步驟 1：寄驗證碼 ----------

# 讀寫的資料表：操作稽核紀錄、忘記密碼驗證碼、使用者帳號
# 功能 C-31、C-32、C-33｜共用程式
def request_code(username, channel="school"):
    """寄驗證碼。channel：school（先寄學校信箱，沒有就寄已驗證的備用信箱）或 backup（只寄備用信箱）。

    回傳 (結果代碼, 還要等幾秒)。結果只有 ok／too_soon／hourly_limit，帳號存不存在都一樣。
    """
    username = (username or "").strip()[:100]
    data = state() or {}
    if data.get("u") != username:
        data = {"u": username, "sent": []}
    now = time.time()
    user = find_user(username)
    sent = [t for t in data.get("sent", []) if now - t < 3600]
    times = sent + _recent_db_times(user)
    last = max(times) if times else None
    if last is not None and now - last < RESEND_SECONDS:
        data["sent"] = sent
        _save(data)
        audit_service.record(None, "password_reset.limited", "user", user.id if user else None, {"limit": "60s"})
        db.session.commit()
        return TOO_SOON, int(RESEND_SECONDS - (now - last)) + 1
    if len(sent) >= HOURLY_LIMIT or len(_recent_db_times(user)) >= HOURLY_LIMIT:
        data["sent"] = sent
        _save(data)
        audit_service.record(None, "password_reset.limited", "user", user.id if user else None, {"limit": "hourly"})
        db.session.commit()
        return HOURLY, 0
    sent.append(now)
    data.update(sent=sent, fails=0, ch=channel, m=shown_school_mask(username, user), ok=None, ok_at=None)
    _save(data)
    _send_code(user, channel)
    db.session.commit()
    return OK, 0


def _send_code(user, channel):
    if user is None:
        audit_service.record(None, "password_reset.request", None, None, {"channel": channel, "result": "no_account"})
        return
    if user.role == "admin":
        # 管理員不開放（畫面和一般帳號一樣），請走事件處理程序
        audit_service.record(None, "password_reset.admin_blocked", "user", user.id, {"channel": channel})
        return
    school, backup = school_address(user), backup_address(user)
    if channel == "backup":
        address, used = backup, "backup"
    else:
        address, used = (school, "school") if school else (backup, "backup")
    if not address:
        audit_service.record(None, "password_reset.request", "user", user.id, {"channel": channel, "result": "no_address"})
        return
    _revoke_open_codes(user)
    code = f"{secrets.randbelow(10 ** 6):06d}"
    salt = secrets.token_hex(16)
    created = _now()
    db.session.add(PasswordResetCode(user_id=user.id, channel=used, salt=salt, code_hash=_hash(salt, code),
                                     attempts=0, created_at=created,
                                     expires_at=created + timedelta(minutes=CODE_MINUTES)))
    status = _deliver(user, address, CODE_SUBJECT, code_body(code), "code")
    audit_service.record(None, "password_reset.code_sent", "user", user.id, {"channel": used, "status": status})


# 讀寫的資料表：操作稽核紀錄
# 功能 C-31｜共用程式
def note_unknown_account():
    """12-03：查不到帳號時畫面直接說明（app/routes/password_reset.py 的 NO_ACCOUNT），這裡只留一筆操作紀錄。"""
    audit_service.record(None, "password_reset.request", None, None, {"channel": "school", "result": "no_account"})
    db.session.commit()


# ---------- 步驟 2：輸入驗證碼 ----------

# 檢查忘記密碼的驗證碼對不對
# 讀寫的資料表：操作稽核紀錄、忘記密碼驗證碼、使用者帳號
# 功能 C-32｜共用程式
def verify_code(code):
    data = state()
    if not data or not data.get("u"):
        return START_OVER
    if data.get("fails", 0) >= MAX_ATTEMPTS:
        return LOCKED
    code = (code or "").strip()
    user = find_user(data["u"])
    row = _active_code(user)
    now = _now()
    if row is not None and row.expires_at < now:
        row.revoked_at = now
        audit_service.record(None, "password_reset.code_expired", "user", user.id, {})
        row = None
    good = bool(row is not None and re.fullmatch(r"\d{6}", code) and _matches(row, code))
    if row is None:
        hmac.compare_digest(_hash("x" * 32, "000000"), _hash("y" * 32, code[:6]))  # 讓時間差不多
    if good:
        row.used_at = now
        data.update(ok=row.id, ok_at=time.time(), fails=0)
        _save(data)
        audit_service.record(None, "password_reset.code_ok", "user", user.id, {"channel": row.channel})
        db.session.commit()
        return OK
    data["fails"] = data.get("fails", 0) + 1
    _save(data)
    locked = data["fails"] >= MAX_ATTEMPTS
    if row is not None:
        row.attempts = (row.attempts or 0) + 1
        if row.attempts >= MAX_ATTEMPTS:
            row.revoked_at = now
            locked = True
            audit_service.record(None, "password_reset.code_locked", "user", user.id, {"attempts": row.attempts})
        else:
            audit_service.record(None, "password_reset.code_wrong", "user", user.id, {"attempts": row.attempts})
    else:
        audit_service.record(None, "password_reset.code_wrong", "user", user.id if user else None, {"attempts": None})
    db.session.commit()
    if locked:
        data["fails"] = MAX_ATTEMPTS
        _save(data)
        return LOCKED
    return WRONG


# ---------- 步驟 3：設新密碼 ----------

# 讀寫的資料表：忘記密碼驗證碼、使用者帳號
# 功能 C-34｜共用程式
def verified_user():
    """驗證碼對了、而且還在時限內，回傳要改密碼的使用者；不然 None。"""
    data = state()
    if not data or not data.get("ok") or not data.get("ok_at"):
        return None
    if time.time() - data["ok_at"] > SET_PASSWORD_MINUTES * 60:
        return None
    user = find_user(data.get("u"))
    row = db.session.get(PasswordResetCode, data["ok"])
    if user is None or user.role == "admin" or row is None or row.user_id != user.id or row.used_at is None:
        return None
    return user


# 讀寫的資料表：操作稽核紀錄、忘記密碼驗證碼
# 功能 C-34｜共用程式
def set_new_password(user, new, confirm):
    """回傳不合格原因清單；空清單代表已改好。"""
    problems = password_policy.check(new, user)
    if new != confirm:
        problems.append("兩次輸入的新密碼不一樣。")
    if problems:
        return problems
    user.set_password(new)  # 雜湊一換，其他裝置的 session 指紋對不上，下一次開頁面就被登出
    _revoke_open_codes(user)
    audit_service.record(user, "password_reset.done", "user", user.id, {})
    results = []
    for kind, address in (("school", school_address(user)), ("backup", backup_address(user))):
        if address:
            results.append(_deliver(user, address, NOTICE_SUBJECT, notice_body(), f"notice-{kind}"))
    audit_service.record(None, "password_reset.notice_sent", "user", user.id, {"count": len(results),
                                                                                "status": sorted(set(results))})
    db.session.commit()
    clear()
    return []
