"""教職員帳號：管理員新增老師、科辦、管理員帳號，科辦加職稱（2026-11-09 使用者決定，11-10 實作）。

科辦帳號不限人數，像大學系辦一樣，用職稱區分：主任、副主任、科助、其他行政人員（可自填）。
帳號可以設初始密碼（依 app/services/password_policy.py 的規則），也可以只用學校 Google 登入
（密碼設成沒有人知道的亂數，要先填學校信箱）。
"""
import re

from app.extensions import db
from app.models import AuditLog, User
from app.services import password_policy

ROLES = {"teacher": "老師", "staff": "科辦", "admin": "管理員"}
STAFF_TITLES = ("主任", "副主任", "代理主任", "科助", "其他行政人員")
USERNAME = re.compile(r"[A-Za-z0-9._-]{3,50}")


# ---------- 最高管理員（使用者 2026-11-26）----------
# 系統只留一個「最高管理員」：誰都不能停用它，其他管理員也不能幫它重設密碼（它自己到「修改密碼」改）；
# 新增、停用其他管理員或幫他們重設密碼，只有最高管理員可以做。其他管理員照常管理導師、科辦、學生。
# 讀寫的資料表：使用者帳號
# 功能 A-03、C-19｜共用程式
def primary_admin():
    """帳號名稱是 PRIMARY_ADMIN_USERNAME（預設 admin）的管理員；沒有就用最早建立的管理員。"""
    from flask import current_app
    name = current_app.config.get("PRIMARY_ADMIN_USERNAME", "admin")
    return (User.query.filter_by(username=name, role="admin").first()
            or User.query.filter_by(role="admin").order_by(User.id).first())


# 是不是主要系統管理員
# 讀寫的資料表：使用者帳號
# 功能 A-03、C-19｜共用程式
def is_primary_admin(user):
    primary = primary_admin()
    return bool(user is not None and primary is not None and user.id == primary.id)


# 讀寫的資料表：使用者帳號
# 功能 A-03、C-19｜共用程式
def management_block(actor, target):
    """actor 不能管理 target 的原因；可以就回傳 None。解除登入鎖定不走這裡（最高管理員被鎖住時也要有人能解）。
    對自己的操作（停用自己、重設自己的密碼）由各路由原本的規則處理（回 400），這裡只管「動別人」。"""
    if actor is not None and target is not None and actor.id == target.id:
        return None
    if is_primary_admin(target):
        return "這是最高管理員帳號，其他人不能停用、重設密碼或修改；最高管理員請自己到「修改密碼」更改。"
    if target.role == "admin" and not is_primary_admin(actor):
        return "只有最高管理員可以管理其他管理員帳號。"
    return None


# 檢查這位管理者能不能管理該帳號，不行就擋下
# 讀寫的資料表：使用者帳號
# 功能 A-03、C-19｜共用程式
def require_can_manage(actor, target):
    from flask import abort
    reason = management_block(actor, target)
    if reason:
        abort(403, description=reason)


# 功能 A-03、C-19｜共用程式
def clean_title(role, title, other=""):
    """科辦職稱：選「其他行政人員」時可以自填（例如「行政助理」）；老師與管理員可留空或自填。"""
    title = (title or "").strip()
    other = (other or "").strip()
    if role == "staff":
        if title not in STAFF_TITLES:
            raise ValueError("請選擇科辦職稱：主任、副主任、代理主任、科助或其他行政人員。")
        if title == "其他行政人員" and other:
            title = other
    elif title == "其他行政人員" and other:
        title = other
    if len(title) > 30:
        raise ValueError("職稱最多 30 個字。")
    return title or None


# 讀寫的資料表：操作稽核紀錄、使用者帳號、使用者身分組
# 功能 A-03｜共用程式
def create(actor, form, staff_domain):
    """依表單建立教職員帳號；輸入錯誤丟 ValueError（訊息給管理員看）。呼叫端 commit。"""
    role = (form.get("role") or "").strip()
    if role == "admin" and not is_primary_admin(actor):
        raise ValueError("只有最高管理員可以新增管理員帳號。")
    if role not in ROLES:
        raise ValueError("請選擇身分：科辦、導師或管理員。")  # 12-28 A-15：和選單一樣叫「導師」
    username = (form.get("username") or "").strip()
    if not USERNAME.fullmatch(username):
        raise ValueError("帳號請用 3～50 個英文字母、數字或 . _ -。")
    if User.query.filter(db.func.lower(User.username) == username.lower()).first():
        raise ValueError("這個帳號已經有人用了。")
    name = (form.get("display_name") or "").strip()
    if not name or len(name) > 100:
        raise ValueError("請填姓名（最多 100 個字）。")
    title = clean_title(role, form.get("job_title"), form.get("job_title_other"))
    email = (form.get("school_email") or "").strip().lower()
    if email:
        if not re.fullmatch(r"[a-z0-9._-]+@" + re.escape(staff_domain), email):
            raise ValueError(f"教職員信箱須為 @{staff_domain}。")
        if User.query.filter(db.func.lower(User.email) == email).first():
            raise ValueError("此學校信箱已綁定其他帳號。")
    google_only = form.get("login") == "google"
    user = User(username=username, display_name=name, role=role, job_title=title, email=email or None)
    if google_only:
        if not email:
            raise ValueError("只用學校 Google 登入時，要填學校信箱。")
        user.set_unknown_password()
    else:
        password = form.get("password") or ""
        problems = password_policy.check(password, user)
        if problems:
            raise ValueError("初始密碼還不能用：" + "".join(problems))
        user.set_password(password)
    db.session.add(user)
    db.session.flush()
    db.session.add(AuditLog(user_id=actor.id, action="staff.account.create", target_type="user", target_id=user.id,
                            detail_json={"role": role, "job_title": title, "google_only": google_only}))
    from app.services import identities
    identities.record_new_account(user, actor)
    return user


# 設定教職員的職稱（科主任、科助等）
# 讀寫的資料表：操作稽核紀錄、使用者身分組
# 功能 A-03｜共用程式
def set_title(actor, account, title, other=""):
    if account.role not in ROLES:
        raise ValueError("學生帳號沒有職稱。")
    new = clean_title(account.role, title, other) if (title or account.role == "staff") else None
    if new != account.job_title:
        db.session.add(AuditLog(user_id=actor.id, action="staff.job_title.update", target_type="user",
                                target_id=account.id, detail_json={"from": account.job_title, "to": new}))
        account.job_title = new
        from app.models import UserIdentity  # 2026-11-28 身分組：目前身分的職稱一起改
        row = UserIdentity.query.filter_by(user_id=account.id, role=account.role).first()
        if row:
            row.job_title = new
