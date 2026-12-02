"""身分組與切換目前身分（2026-11-28 使用者決定，設計：docs/superpowers/specs/2026-11-28-identity-groups-design.md）。

- `users.role`／`users.job_title` 是目前身分；切換就改這兩欄，現有權限檢查照目前身分，不用改。
- 身分組只能是老師或科辦；管理員與學生帳號不能有身分組，也不能切換成管理員或學生（避免繞過管理員的雙重驗證）。
- 還沒有任何身分組資料的帳號（遷移前或測試直接建的），視為只有目前身分。
- 給、拿掉、切換都寫操作紀錄；呼叫端 commit。
"""
from app.extensions import db
from app.models import AuditLog, User, UserIdentity

GRANTABLE = ("teacher", "staff")
LABELS = {"teacher": "老師", "staff": "科辦"}


def _rows(user):
    return UserIdentity.query.filter_by(user_id=user.id).order_by(UserIdentity.role.desc()).all()


# 讀寫的資料表：使用者身分組
# 很多功能都會用到（共 33 個功能），改這裡會影響全站，改之前先跑完整測試
def available(user):
    """可以切換成的身分：[(role, job_title)]，老師在前。"""
    if user.role not in GRANTABLE:
        return []
    rows = _rows(user)
    if not rows:
        return [(user.role, user.job_title)]
    return [(row.role, row.job_title) for row in rows]


# 讀寫的資料表：使用者身分組
# 很多功能都會用到（共 32 個功能），改這裡會影響全站，改之前先跑完整測試
def has_role(user, role):
    return any(item_role == role for item_role, _ in available(user))


# 身分的中文名稱
def label(role, job_title):
    if role == "staff":
        return f"科辦：{job_title}" if job_title else "科辦"
    return "老師"


def _ensure_current_row(user, actor=None):
    """第一次動到身分組時，先把目前身分補成一筆，免得給了新身分後原本的身分不見。"""
    if not _rows(user):
        db.session.add(UserIdentity(user_id=user.id, role=user.role, job_title=user.job_title,
                                    granted_by=actor.id if actor else None))
        db.session.flush()


def _check_account(user):
    if user.role not in GRANTABLE:
        raise ValueError("只有老師、科辦帳號可以有身分組；管理員與學生帳號不行。")


# 讀寫的資料表：使用者身分組
# 功能 A-03｜共用程式
def record_new_account(user, actor=None):
    """建立老師或科辦帳號時一起寫一筆身分組。"""
    if user.role in GRANTABLE:
        _ensure_current_row(user, actor)


# 替帳號加上一個身分（例如老師兼科助）
# 讀寫的資料表：操作稽核紀錄、使用者身分組
# 功能 C-19｜共用程式
def grant(actor, user, role, job_title=None, other=""):
    from app.services.staff_accounts import clean_title
    if role not in GRANTABLE:
        raise ValueError("身分組只能是老師或科辦。")
    _check_account(user)
    title = clean_title(role, job_title, other) if role == "staff" else None
    _ensure_current_row(user, actor)
    row = UserIdentity.query.filter_by(user_id=user.id, role=role).first()
    if row:
        if role == "staff":  # 老師的 job_title 是職級（例如副教授），再給一次老師身分不能把它清掉（11-29 檢視）
            row.job_title = title
        title = row.job_title
    else:
        row = UserIdentity(user_id=user.id, role=role, job_title=title, granted_by=actor.id)
        db.session.add(row)
    if user.role == role:
        user.job_title = title  # 目前就是這個身分：職稱一起更新
    db.session.flush()
    db.session.add(AuditLog(user_id=actor.id, action="identity.add", target_type="user", target_id=user.id,
                            detail_json={"role": role, "job_title": title}))
    return row


# 移除帳號的某個身分
# 讀寫的資料表：操作稽核紀錄、使用者身分組
# 功能 C-19｜共用程式
def revoke(actor, user, role):
    _check_account(user)
    _ensure_current_row(user, actor)
    rows = _rows(user)
    target = next((row for row in rows if row.role == role), None)
    if not target:
        raise ValueError("這個帳號沒有這個身分組。")
    if len(rows) == 1:
        raise ValueError("至少要留一個身分組。")
    db.session.delete(target)
    db.session.flush()
    if user.role == role:
        rest = _rows(user)[0]
        user.role, user.job_title = rest.role, rest.job_title
    db.session.add(AuditLog(user_id=actor.id, action="identity.remove", target_type="user", target_id=user.id,
                            detail_json={"role": role, "job_title": target.job_title}))


# 使用者切換目前使用的身分
# 讀寫的資料表：操作稽核紀錄、使用者身分組
# 功能 C-19｜共用程式
def switch(user, role):
    match = next(((r, t) for r, t in available(user) if r == role), None)
    if role not in GRANTABLE or not match:
        raise ValueError("你沒有這個身分組。")
    before = (user.role, user.job_title)
    user.role, user.job_title = match
    db.session.add(AuditLog(user_id=user.id, action="identity.switch", target_type="user", target_id=user.id,
                            detail_json={"from": list(before), "to": list(match)}))


# 讀寫的資料表：使用者帳號、使用者身分組
# 功能 A-10、A-36、C-15、F-18、S-59｜共用程式
def teacher_ids_subquery():
    """有老師身分的帳號編號（目前身分是老師，或身分組裡有老師）：查「別人是不是導師」用這個。"""
    granted = db.session.query(UserIdentity.user_id).filter(UserIdentity.role == "teacher")
    current = db.session.query(User.id).filter(User.role == "teacher")
    return granted.union(current)
