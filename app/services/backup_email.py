"""學生綁定備用信箱（使用者 2026-11-13）：用來把備審打包寄給自己。

- 備審裡有成績與個資，所以備用信箱要先驗證：系統寄一封有連結的信，學生登入後點連結才算綁定。
- 驗證連結用 SECRET_KEY 簽章，內含使用者編號與信箱，24 小時有效；換信箱後舊連結失效。資料庫不存代碼。
- 學校信箱（users.email，由學校 Google 登入或管理員設定）不用再驗證，可以直接收。
- 操作紀錄只記動作，不記信箱。
"""
import re
from datetime import datetime, timezone

from flask import current_app
from itsdangerous import BadData, URLSafeTimedSerializer

from app.services import audit_service, email_notify

SALT = "backup-email"
MAX_AGE = 24 * 60 * 60
VERIFY_SUBJECT = "【資管科學習歷程】請確認你的備用信箱"
# 12-02 夜間防呆（S1-18）：舊規則只要有 @ 和點就收，`<b>x</b>@e.test` 也能存。
# 帳號部分只收英數與 `._%+-`，網域只收英數、`.`、`-`，最後一段至少兩個英文字母。實習履歷信箱也用同一條規則。
_ADDRESS = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}$")


# 功能 C-02、S-25｜共用程式
def is_valid_address(address, limit=254):
    """信箱格式是否正確（給其他頁面共用，例如實習履歷）。

    12-02 使用者收到退信：有人把備用信箱填成兩百多個 a＋@x.com，系統照樣寄驗證信。
    信箱規格（RFC 5321）規定 @ 前面最多 64 字、網域每一段最多 63 字、整個最多 254 字，超過的信箱不可能收得到信。
    """
    address = (address or "").strip()
    if len(address) > min(limit, 254) or not _ADDRESS.fullmatch(address):
        return False
    local, _, domain = address.rpartition("@")
    return len(local) <= 64 and all(len(part) <= 63 for part in domain.split("."))


# 功能 C-02｜共用程式
class InvalidAddress(ValueError):
    """信箱格式不對；訊息給學生看。"""


def _serializer():
    return URLSafeTimedSerializer(current_app.config["SECRET_KEY"], salt=SALT)


# 功能 C-01、C-02｜共用程式
def make_token(user):
    return _serializer().dumps({"u": user.id, "e": user.backup_email})


# 產生備用信箱驗證的網址路徑
# 功能 C-01、C-02｜共用程式
def verify_path(user):
    return f"/account/backup-email/verify/{make_token(user)}"


# 產生備用信箱驗證的完整網址（寄信用）
# 功能 C-02｜共用程式
def verify_url(user):
    return f"{email_notify.site_url()}{verify_path(user)}"


RESEND_SECONDS = 60
HOURLY_LIMIT = 5


def send_wait_seconds(user, now=None):
    """還要等幾秒才能再寄確認信；0 表示可以寄。一小時滿 5 封回傳 3600（12-02，和忘記密碼同樣的限制）。"""
    from datetime import timedelta
    from app.models import AuditLog
    now = now or datetime.now(timezone.utc)
    rows = (AuditLog.query.filter(AuditLog.user_id == user.id, AuditLog.action == "user.backup_email_request",
                                  AuditLog.created_at >= (now - timedelta(hours=1)).replace(tzinfo=None))
            .order_by(AuditLog.created_at.desc()).all())
    if len(rows) >= HOURLY_LIMIT:
        return 3600
    if rows:
        last = rows[0].created_at
        last = last.replace(tzinfo=timezone.utc) if last.tzinfo is None else last
        passed = (now - last).total_seconds()
        if passed < RESEND_SECONDS:
            return int(RESEND_SECONDS - passed) + 1
    return 0


# 讀寫的資料表：操作稽核紀錄
# 功能 C-02｜共用程式
def request_binding(user, address):
    """記下還沒驗證的備用信箱並寄驗證信；回傳寄信結果（sent／logged／failed）。"""
    address = (address or "").strip()
    if not is_valid_address(address):
        raise InvalidAddress("信箱格式不對，請再檢查一次（帳號只能有英文、數字與 . _ % + -，例如 name@gmail.com）。")
    user.backup_email = address
    user.backup_email_verified_at = None
    body = (f"{user.display_name} 您好：\n\n"
            "你在資管科智慧學習歷程系統填了這個信箱當備用信箱。請先登入系統，再開啟下面的連結完成確認"
            "（24 小時內有效）：\n"
            f"{verify_url(user)}\n\n"
            "如果不是你本人填的，請不要點連結，這個信箱就不會被綁定。這封信由系統自動寄出，請勿直接回覆。\n")
    status = email_notify.deliver(address, VERIFY_SUBJECT, body, user_id=user.id)
    audit_service.record(user, "user.backup_email_request", "user", user.id, {"status": status})
    return status


# 讀寫的資料表：操作稽核紀錄
# 功能 C-02｜共用程式
def verify(user, token):
    """登入的學生點驗證連結；成功回傳 True。連結過期、被改過、不是本人、信箱已換都回傳 False。"""
    try:
        data = _serializer().loads(token, max_age=MAX_AGE)
    except BadData:
        return False
    if not isinstance(data, dict) or data.get("u") != user.id or not user.backup_email \
            or data.get("e") != user.backup_email:
        return False
    user.backup_email_verified_at = datetime.now(timezone.utc)
    audit_service.record(user, "user.backup_email_verify", "user", user.id)
    return True


# 比對表單上的地址與待確認地址，避免確認到後來改過的地址。
# 讀寫的資料表：操作稽核紀錄
# 功能 A-03｜共用程式
def admin_confirm(actor, user, expected_address):
    """管理員代為確認（B30，2026-11-16）：系統沒有寄信帳號時，學生收不到確認信。

    學生當面或用學校信箱告訴管理員自己的備用信箱，管理員核對一字不差後按確認。
    expected_address 是管理員頁面上看到的信箱；學生在這之間換過信箱就不確認（回傳 False），
    沒填或已確認也回傳 False。操作紀錄記是哪位管理員確認的，不記信箱。
    """
    if user is None or user.role != "student" or not user.backup_email or user.backup_email_verified_at:
        return False
    if (expected_address or "").strip() != user.backup_email:
        return False
    user.backup_email_verified_at = datetime.now(timezone.utc)
    audit_service.record(actor, "user.backup_email_admin_verify", "user", user.id)
    return True


# 讀寫的資料表：使用者帳號
# 功能 A-03｜共用程式
def pending(limit=200):
    """還沒確認的備用信箱（給管理員帳號管理頁）。"""
    from app.models import User
    return (User.query.filter(User.role == "student", User.backup_email.isnot(None),
                              User.backup_email_verified_at.is_(None))
            .order_by(User.username.asc()).limit(limit).all())


# 移除使用者的備用信箱
# 讀寫的資料表：操作稽核紀錄
# 功能 C-02｜共用程式
def remove(user):
    user.backup_email = None
    user.backup_email_verified_at = None
    audit_service.record(user, "user.backup_email_remove", "user", user.id)


# 功能 S-57、S-59｜共用程式
def recipients(user):
    """這位學生可以收備審打包的信箱：學校信箱，以及已驗證的備用信箱。"""
    result = []
    if (user.email or "").strip():
        result.append({"key": "school", "label": "學校信箱", "address": user.email.strip()})
    if user.backup_email and user.backup_email_verified_at:
        result.append({"key": "backup", "label": "備用信箱", "address": user.backup_email})
    return result
