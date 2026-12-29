"""主任可開關的導師權限（使用者 2026-11-26：導師也要歸主任的權限管理）。

和科助權限同一套做法：只列導師「原本就能做、但不是每個學校都想開放」的事，預設全部開啟＝維持現狀。
查看本班學生、確認或退回備審、段落留言、看佐證是導師的核心工作，不能關（關了導師就沒辦法審），所以不列。
直接修改學生自傳和段落留言是同一個表單，拆開風險高，這次不列。
開關存在 `SystemSetting`（鍵 `teacher_perm.*`），每次切換寫操作紀錄；主任、副主任與管理員永遠不受影響。
"""
from flask import abort

from app.extensions import db

KEY_PREFIX = "teacher_perm."

PERMISSIONS = [
    {"key": "class_export", "group": "資料匯出與摘要", "label": "匯出班級 Excel",
     "does": "在「學生名單」把全班總覽與統計下載成 Excel。",
     "off_effect": "導師的「匯出 Excel」按鈕消失，直接開下載網址也會顯示沒有權限。"},
    {"key": "student_summary", "group": "資料匯出與摘要", "label": "查看學生資料摘要",
     "does": "在學生資料頁產生這位學生的資料摘要（只在本機統計，不傳送個人資料）。",
     "off_effect": "學生資料頁的「查看學生資料摘要」按鈕消失，後端也會拒絕。"},
    {"key": "remind", "group": "提醒學生", "label": "送提醒給學生",
     "does": "提醒學生準備某個目標校系，或在工作台針對缺口（缺學分、退回未修改等）提醒學生；學生會收到站內通知。",
     "off_effect": "「提醒學生準備這個校系」與工作台的「提醒學生」都會消失，後端也會拒絕。"},
    {"key": "term_review", "group": "其他功能", "label": "學期回顧",
     "does": "用本班彙總人數產生學期回顧草稿，並確認或刪除每條建議。",
     "off_effect": "導師側欄不再出現「學期回顧」，直接開網址顯示沒有權限。"},
    {"key": "bio_ai", "group": "其他功能", "label": "用小助手改寫學生自傳",
     "does": "在自傳審閱頁選一段文字，按「小助手幫我改」產生改寫建議（要有 AI 金鑰才會動）。",
     "off_effect": "審閱頁不再出現「小助手幫我改」，後端也會拒絕；導師仍可自己修改與留言。"},
]

KEYS = [item["key"] for item in PERMISSIONS]


def _row(key):
    from app.models import SystemSetting
    return SystemSetting.query.filter_by(key=KEY_PREFIX + key).first()


# 讀寫的資料表：系統設定
# 功能 F-27｜共用程式
def settings():
    """目前每個開關的狀態 {key: bool}；沒設定過就是開啟。"""
    from app.models import SystemSetting
    rows = {row.key: row.value for row in SystemSetting.query.filter(SystemSetting.key.like(KEY_PREFIX + "%")).all()}
    return {key: rows.get(KEY_PREFIX + key, "1") != "0" for key in KEYS}


# 讀寫的資料表：系統設定
# 功能 C-11、S-15、T-09、T-12、T-18、T-23｜共用程式
def allowed(user, key):
    """導師看開關；其他角色（主任、管理員…）不受這組開關影響。"""
    if user is None:
        return False
    if user.role != "teacher":
        return True
    row = _row(key)
    return not (row and row.value == "0")


# 讀寫的資料表：系統設定
# 功能 T-09、T-12、T-18、T-23｜共用程式
def require(user, key):
    """後端強制檢查：沒有權限就 403。"""
    if not allowed(user, key):
        abort(403)


# 讀寫的資料表：操作稽核紀錄、系統設定
# 功能 F-27｜共用程式
def save(actor, wanted):
    """wanted: {key: bool}。只有狀態真的變了才寫操作紀錄；呼叫端負責 commit。回傳有變動的項目標籤。"""
    from app.models import AuditLog, SystemSetting
    current = settings()
    changed = []
    for item in PERMISSIONS:
        key = item["key"]
        if key not in wanted or bool(wanted[key]) == current[key]:
            continue
        row = _row(key)
        value = "1" if wanted[key] else "0"
        if row:
            row.value, row.updated_by_id = value, actor.id
        else:
            db.session.add(SystemSetting(key=KEY_PREFIX + key, value=value, updated_by_id=actor.id))
        db.session.add(AuditLog(user_id=actor.id, action="staff.teacher_permission", target_type="system_setting",
                                detail_json={"key": key, "label": item["label"], "from": current[key], "to": bool(wanted[key])}))
        changed.append(item["label"])
    return changed
