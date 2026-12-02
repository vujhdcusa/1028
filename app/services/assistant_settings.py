"""小助手能查哪些資料：管理員在「小助手」頁逐項開關，學生端與導師端分開（2026-12-01 使用者要求）。

- 設定存在 SystemSetting，一個角色一列：鍵 assistant.disabled_tools.<角色>，值是關掉的工具名稱（逗號分開）。
  沒設定過＝全部開啟。（value 欄位最多 255 字，所以不把兩個角色塞在同一列。）
- 「查科上規定」鎖住不能關：小助手回答規定一定要有文件依據，關掉它只會讓 AI 憑印象回答。
- 每次儲存都寫操作紀錄；只是不讓小助手讀，資料本身不動。
"""
from app.extensions import db

SETTING_PREFIX = "assistant.disabled_tools."
SAVE_ACTION = "assistant_tools_update"
PREVIEW_ACTION = "assistant_data_preview"
ROLES = ("student", "teacher")
LOCKED = {"search_department_rules": "回答科上規定一定要有文件依據；關掉它，小助手只能憑印象回答，所以不能關。"}


def _registries():
    from app.services.assistant_tools import STUDENT_TOOLS, TEACHER_TOOLS
    return {"student": STUDENT_TOOLS, "teacher": TEACHER_TOOLS}


# 讀寫的資料表：系統設定
# 功能 A-17、C-06｜共用程式
def disabled():
    """{"student": set(關掉的工具), "teacher": set(...)}。讀不到設定＝全部開啟。"""
    from sqlalchemy.exc import SQLAlchemyError

    from app.models import SystemSetting
    registries = _registries()
    result = {role: set() for role in ROLES}
    try:
        with db.session.no_autoflush:
            rows = SystemSetting.query.filter(SystemSetting.key.in_([SETTING_PREFIX + r for r in ROLES])).all()
    except SQLAlchemyError:
        return result
    for row in rows:
        role = row.key[len(SETTING_PREFIX):]
        result[role] = {name for name in (row.value or "").split(",")
                        if name in registries[role] and name not in LOCKED}
    return result


# 小助手對這個身分是否開放查這類資料（管理員可在小助手權限頁開關）
# 讀寫的資料表：系統設定
# 功能 C-06｜共用程式
def is_on(role, name):
    return name not in disabled().get(role, set())


# 讀寫的資料表：系統設定
# 功能 C-06｜共用程式
def turned_off_labels(role):
    """關掉的工具中文名稱（給小助手的開場說明用，讓它知道哪些不能查）。"""
    registry = _registries().get(role, {})
    off = disabled().get(role, set())
    return [registry[name][2] for name in registry if name in off]


# 讀寫的資料表：操作稽核紀錄、系統設定
# 功能 A-17｜共用程式
def save(actor, off_by_role):
    """off_by_role：{"student": [要關的工具], "teacher": [...]}。鎖住的、不存在的工具會被略過。
    寫設定與操作紀錄，呼叫端負責 commit。回傳有沒有變動。"""
    from app.models import AuditLog, SystemSetting
    registries = _registries()
    before = disabled()
    after = {role: sorted(name for name in set(off_by_role.get(role, []))
                          if name in registries[role] and name not in LOCKED) for role in ROLES}
    if {role: set(names) for role, names in after.items()} == before:
        return False
    for role in ROLES:
        key, value = SETTING_PREFIX + role, ",".join(after[role])
        row = SystemSetting.query.filter_by(key=key).first()
        if row:
            row.value, row.updated_by_id = value, actor.id
        else:
            db.session.add(SystemSetting(key=key, value=value, updated_by_id=actor.id))
    db.session.add(AuditLog(user_id=actor.id, action=SAVE_ACTION, target_type="system_setting",
                            detail_json={"from": {role: sorted(names) for role, names in before.items()}, "to": after}))
    return True
