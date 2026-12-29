"""登入錯誤次數限制（2026-11-12，比照管理員登入頁 2026-11-10 的規則）。

- 密碼：只用在管理員登入頁（同一個帳號或同一個 IP，15 分鐘內錯 5 次鎖 15 分鐘）。
  學生與教職員帳號不鎖：學號容易被別人知道，鎖帳號等於讓任何人都能把同學擋在外面（使用者 2026-11-12 決定）。
  2026-11-30 起共用一個登入頁：管理員帳號從哪一頁登入都算進同一個鎖定次數。
- 雙重驗證（六位數驗證碼）：同一個帳號錯 5 次鎖 15 分鐘。
- 次數全部從操作紀錄（audit_logs，資料庫）算，清掉瀏覽器 Cookie 也不會重算。
- 登入成功、或管理員在帳號管理按「解除鎖定」之後，之前的錯誤不再計入。
- 鎖定（account.locked）與解鎖（account.unlocked）都寫進操作紀錄。
- 2026-12-01 使用者：「最高管理員也鎖住了，又剛好被駭客入侵，不就完了」→ 直接在伺服器電腦上開
  （two_factor.direct_local_request：127.0.0.1、主機名稱 localhost、沒有 X-Forwarded-For）的管理員登入
  不受帳號鎖定與同 IP 限制，密碼仍要對；打錯另記 admin.login_failed_local，不算進公開網址的次數。
  經 ngrok 等公開網址進來的照樣鎖，駭客從外面繞不過。
"""
from datetime import datetime, timedelta, timezone

from flask import request

from app.extensions import db
from app.models import AuditLog, User
from app.services import audit_service

MAX_FAILURES = 5
LOCK_MINUTES = 15
IP_LIMITS = {"admin": 5, "login": 30}
PASSWORD_ACTIONS = {"admin": "admin.login_failed", "student": "student.login_failed", "staff": "staff.login_failed"}
UNKNOWN_ACTION = "login.failed"  # 查無帳號，或不檢查密碼就擋下的嘗試
ROLE_ACTIONS = {"student": "student", "teacher": "staff", "staff": "staff"}
TWO_FACTOR_ACTION = "two_factor.failed"
LOCKED_ACTION = "account.locked"
UNLOCKED_ACTION = "account.unlocked"
SUCCESS_ACTIONS = ("student.login", "user.login")
LOCAL_FAILED_ACTION = "admin.login_failed_local"  # 伺服器電腦上打錯：只留紀錄，不算次數
SCAN_LIMIT = 500


def _now():
    return datetime.now(timezone.utc)


def _aware(moment):
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def _recent(actions):
    since = _now() - timedelta(minutes=LOCK_MINUTES)
    rows = (AuditLog.query.filter(AuditLog.action.in_(actions))
            .order_by(AuditLog.id.desc()).limit(SCAN_LIMIT).all())
    return [row for row in rows if _aware(row.created_at) >= since]


# 12-02 多人同時使用測試：經公開網址（ngrok）進來的人，伺服器看到的來源全部是本機的通道程式（127.0.0.1），
# 30 位觀眾各打錯一次，整個公開網址連同伺服器電腦自己都被擋 15 分鐘。
# 改成：來源是本機、而且帶 X-Forwarded-For 時，用通道加上的最後一段當作「哪一台電腦」；
# 前面幾段是對方自己能填的，不採用。直接連進來（不是本機轉送）的照舊用連線位址。
CLIENT_IP_KEY = "client_ip"


def client_ip():
    ip = request.remote_addr
    if ip in ("127.0.0.1", "::1"):
        last = (request.headers.get("X-Forwarded-For") or "").split(",")[-1].strip()
        if last:
            return last[:45]
    return ip


def _row_ip(row):
    """這筆錯誤紀錄是哪一台電腦：有記通道後面的來源就用它，舊紀錄用連線位址。"""
    return (row.detail_json or {}).get(CLIENT_IP_KEY) or row.ip_address


def _failure_detail(username):
    return {"username": (username or "")[:100], CLIENT_IP_KEY: client_ip()}


def _username(row):
    return (row.detail_json or {}).get("username")


def _reset_id(username):
    """這個帳號最近一次「登入成功」或「被解鎖」的紀錄編號；之前的錯誤不算。"""
    user = User.query.filter_by(username=username).first() if username else None
    newest = 0
    unlock = (AuditLog.query.filter_by(action=UNLOCKED_ACTION).order_by(AuditLog.id.desc()).limit(50).all())
    newest = max([row.id for row in unlock if _username(row) == username] or [0])
    if user is not None:
        success = (AuditLog.query.filter(AuditLog.user_id == user.id, AuditLog.action.in_(SUCCESS_ACTIONS))
                   .order_by(AuditLog.id.desc()).first())
        if success:
            newest = max(newest, success.id)
    return newest


def _account_failures(rows, username, user_id=None):
    reset = _reset_id(username)
    return [row for row in rows if row.id > reset
            and (_username(row) == username or (user_id is not None and row.user_id == user_id))]


def _wait_minutes(failures):
    """最早那一筆（第 N 筆裡最舊的）滿 15 分鐘就解鎖。"""
    oldest = min(_aware(row.created_at) for row in failures[:MAX_FAILURES])
    remaining = oldest + timedelta(minutes=LOCK_MINUTES) - _now()
    return max(1, -(-int(remaining.total_seconds()) // 60))


# ---------- 密碼 ----------

# 讀寫的資料表：操作稽核紀錄、使用者帳號
# 功能 A-35、C-21、F-15｜共用程式
def password_status(portal, username):
    """回傳 (被鎖住了嗎, 還要等幾分鐘)。"""
    rows = _recent([PASSWORD_ACTIONS[portal]])
    mine = _account_failures(rows, username)
    if len(mine) >= MAX_FAILURES:
        return True, _wait_minutes(mine)
    ip = client_ip()
    by_ip = [row for row in rows if _row_ip(row) == ip]
    if len(by_ip) >= IP_LIMITS[portal]:
        return True, _wait_minutes(by_ip[:IP_LIMITS[portal]][-MAX_FAILURES:])
    return False, 0


# 讀寫的資料表：操作稽核紀錄
# 功能 C-21、F-15｜共用程式
def ip_status():
    """共用登入頁只擋「同一個 IP 短時間猜太多次」，不分帳號身分都算在一起（分開算會透露哪個是管理員帳號）。
    回傳 (被擋了嗎, 還要等幾分鐘)。11-26 驗收：原本學生與教職員完全沒有防暴力猜密碼。"""
    limit = IP_LIMITS["login"]
    rows = _recent(list(PASSWORD_ACTIONS.values()) + [UNKNOWN_ACTION])
    ip = client_ip()
    by_ip = [row for row in rows if _row_ip(row) == ip]
    if len(by_ip) >= limit:
        return True, _wait_minutes(by_ip[:limit][-MAX_FAILURES:])
    return False, 0


# 讀寫的資料表：操作稽核紀錄
# 功能 C-21、F-15｜共用程式
def record_ip_failure(role, username):
    """記一次密碼錯誤（只為了算同一個 IP 的次數，不鎖帳號）；role 是帳號的身分，查無帳號給 None。"""
    action = PASSWORD_ACTIONS.get(ROLE_ACTIONS.get(role), UNKNOWN_ACTION)
    audit_service.record(None, action, detail=_failure_detail(username))
    db.session.commit()


# 讀寫的資料表：操作稽核紀錄、使用者帳號
# 功能 A-35、C-21、F-15｜共用程式
def record_password_failure(portal, username):
    """記一次密碼錯誤；回傳還能試幾次（0 表示這次之後就鎖了）。"""
    username = (username or "")[:100]
    audit_service.record(None, PASSWORD_ACTIONS[portal], detail=_failure_detail(username))
    db.session.flush()
    mine = _account_failures(_recent([PASSWORD_ACTIONS[portal]]), username)
    left = MAX_FAILURES - len(mine)
    if left <= 0 and len(mine) == MAX_FAILURES:
        user = User.query.filter_by(username=username).first()
        audit_service.record(None, LOCKED_ACTION, "user", user.id if user else None,
                             detail={"username": username, "kind": "password", "portal": portal})
    db.session.commit()
    return max(0, left)


# 功能 A-35、C-21、F-15｜共用程式
def server_local():
    """這次是不是直接在伺服器電腦上開（不是經過公開網址）；是的話管理員登入不受鎖定。"""
    from app.services.two_factor import direct_local_request
    return direct_local_request()


# 讀寫的資料表：操作稽核紀錄
# 功能 A-35、C-21、F-15｜共用程式
def record_local_failure(username):
    """伺服器電腦上管理員密碼打錯：留操作紀錄，但不算進鎖定次數。"""
    audit_service.record(None, LOCAL_FAILED_ACTION, detail={"username": (username or "")[:100]})
    db.session.commit()


# 同一台電腦密碼錯太多次時的提示文字
# 功能 C-21、F-15｜共用程式
def ip_locked_message(minutes):
    return f"這台電腦短時間內輸錯密碼太多次，請 {minutes} 分鐘後再試。忘記密碼請洽導師或系統管理員。"


# 帳號被鎖住時的提示文字
# 功能 A-35｜共用程式
def locked_message(minutes):
    return (f"密碼錯太多次，這個帳號暫時鎖住了。請 {minutes} 分鐘後再試，或請系統管理員解除鎖定。"
            "管理員直接在伺服器電腦上開 localhost 網址登入，不受這個限制。")


# 密碼錯誤時的提示文字（含剩幾次機會）
# 功能 A-35｜共用程式
def wrong_password_message(left):
    if left <= 0:
        return locked_message(LOCK_MINUTES)
    return f"帳號或密碼錯誤（還可以再試 {left} 次，錯 {MAX_FAILURES} 次會鎖 {LOCK_MINUTES} 分鐘）。"


# ---------- 雙重驗證 ----------

# 第二步驗證是否錯太多次被鎖
# 讀寫的資料表：操作稽核紀錄、使用者帳號
# 功能 C-37、C-38｜共用程式
def two_factor_status(user):
    mine = _account_failures(_recent([TWO_FACTOR_ACTION]), user.username, user.id)
    if len(mine) >= MAX_FAILURES:
        return True, _wait_minutes(mine)
    return False, 0


# 記錄一次第二步驗證失敗
# 讀寫的資料表：操作稽核紀錄、使用者帳號
# 功能 C-37、C-38｜共用程式
def record_two_factor_failure(user):
    audit_service.record(user, TWO_FACTOR_ACTION, "user", user.id, detail={"username": user.username})
    db.session.flush()
    mine = _account_failures(_recent([TWO_FACTOR_ACTION]), user.username, user.id)
    left = MAX_FAILURES - len(mine)
    if len(mine) == MAX_FAILURES:
        audit_service.record(user, LOCKED_ACTION, "user", user.id,
                             detail={"username": user.username, "kind": "two_factor"})
    db.session.commit()
    return max(0, left)


# 第二步驗證被鎖時的提示文字
# 功能 C-37、C-38｜共用程式
def two_factor_locked_message(minutes):
    return f"驗證碼錯太多次，這個帳號暫時鎖住了。請 {minutes} 分鐘後再試，或請系統管理員解除鎖定。"


# ---------- 管理員帳號管理 ----------

# 讀寫的資料表：操作稽核紀錄、使用者帳號
# 功能 A-03｜共用程式
def locked_usernames():
    """目前被鎖住的帳號（密碼或驗證碼），給帳號管理頁顯示「解除鎖定」。"""
    rows = _recent(list(PASSWORD_ACTIONS.values()) + [TWO_FACTOR_ACTION])
    result = set()
    for name in {_username(row) for row in rows if _username(row)}:
        for action in list(PASSWORD_ACTIONS.values()) + [TWO_FACTOR_ACTION]:
            if len(_account_failures([r for r in rows if r.action == action], name)) >= MAX_FAILURES:
                result.add(name)
    return result


# 管理員解除帳號鎖定（會留紀錄）
# 讀寫的資料表：操作稽核紀錄
# 功能 A-03｜共用程式
def unlock(actor, target):
    audit_service.record(actor, UNLOCKED_ACTION, "user", target.id, detail={"username": target.username})
