"""主任可開關的科助權限（2026-11-25 第 6 項）。

只列科助在程式裡「原本就能做」的事（盤點見開發日誌），預設全部開啟＝維持現狀。
2026-11-26 使用者決定：科助也要看個別學生的證照、不及格／重修、缺曠、獎懲，新增「查看全年級學生」（預設開，主任可關）。
科主任（含副主任）與管理員永遠可以；開關套用在科助與其他行政人員（職稱非主任、副主任的科辦帳號）。
電子獎狀已整個拿掉，不列。開關存在 `SystemSetting`，每次切換寫操作紀錄。
"""
from flask import abort

from app.extensions import db
from app.services import staff_roles

KEY_PREFIX = "assistant_perm."

PERMISSIONS = [
    {"key": "meeting_view", "group": "資料查看", "label": "查看達成率與預警",
     "does": "看各班、各年級的畢業門檻達成率與預警人數（缺曠與名單要另外開「查看全年級學生」）。",
     "off_effect": "科助的側欄不再出現「達成率與預警」，直接開網址也會顯示沒有權限；匯出 Excel 也會一併無法使用。"},
    {"key": "student_view", "group": "資料查看", "label": "查看全年級學生（成績、證照、不及格與重修、缺曠、獎懲）",
     "does": "看全年級學生名單與每位學生的詳細資料，包含成績、不及格與需重修科目、證照原檔、缺曠合計與獎懲（記過）；"
             "達成率與預警的數字可以點開看名單，預警也會算進缺曠。每次打開學生詳細頁都留下操作紀錄。",
     "off_effect": "科助的側欄不再出現「全年級學生」，直接開網址顯示沒有權限；達成率與預警回到只看彙總數字、不含缺曠。"},
    {"key": "meeting_export", "group": "資料查看", "label": "匯出達成率與預警 Excel",
     "does": "把達成率與預警表格下載成 Excel。",
     "off_effect": "科助仍可在畫面上看數字，但「匯出 Excel」按鈕消失，網址也無法下載。"},
    {"key": "grade_overview", "group": "資料查看", "label": "查看年級總覽",
     "does": "看專一到專五的統計（只算已確認資料）。",
     "off_effect": "科助的側欄不再出現「年級總覽」，直接開網址顯示沒有權限。"},
    {"key": "transfer_review", "group": "轉學生與轉科", "label": "轉科案件核對與退回",
     "does": "轉科案件的第一關：核對無誤後送主任，或退回請管理員更正。",
     "off_effect": "科助無法再核對或退回轉科案件，也看不到案件清單；案件會停在「待科助核對」，要由主任自己退回或改請管理員處理，進度可能因此延後。"},
    {"key": "transfer_credit", "group": "轉學生與轉科", "label": "確認轉學生抵免進度",
     "does": "在「轉學生」頁對每位轉學生按「確認」或「取消確認」，表示抵免資料已核對。",
     "off_effect": "科助仍可查閱轉學生名單，但「確認」與「取消確認」按鈕消失；抵免進度只能由主任確認。"},
    {"key": "form_manage", "group": "表單下載區", "label": "上架與更新表單",
     "does": "手動上架表單、修改名稱與開放對象、上傳新版本、下架表單（上架仍要主任核准）。",
     "off_effect": "科助只能瀏覽與下載表單，不能上架、修改、傳新版或下架；表單有錯要請主任處理。"},
    {"key": "form_category", "group": "表單下載區", "label": "管理表單分類",
     "does": "新增表單分類、修改分類名稱、排序與啟用。",
     "off_effect": "分類固定不變，科助不能新增或調整；新表單只能放進既有分類。"},
    {"key": "form_sync", "group": "表單下載區", "label": "從學校網站同步表單與檢查連結",
     "does": "按鈕到學校與資管科官網抓新表單（新表單仍要主任核准），以及檢查表單連結有沒有失效。",
     "off_effect": "科助不能自己更新官網表單或檢查連結，表單可能比官網舊，失效連結要等主任發現。"},
]
KEYS = [item["key"] for item in PERMISSIONS]
DENIED_TEXT = "這一項主任沒有開給你，要用請找主任。"


def _row(key):
    from app.models import SystemSetting
    return SystemSetting.query.filter_by(key=KEY_PREFIX + key).first()


# 讀寫的資料表：系統設定
# 功能 F-26｜共用程式
def settings():
    """目前每個開關的狀態 {key: bool}；沒設定過就是開啟（維持現狀）。"""
    from app.models import SystemSetting
    rows = {row.key: row.value for row in SystemSetting.query.filter(SystemSetting.key.like(KEY_PREFIX + "%")).all()}
    return {key: rows.get(KEY_PREFIX + key, "1") != "0" for key in KEYS}


# 讀寫的資料表：系統設定
# 功能 C-11、C-28、F-11、F-13、F-17、F-19、F-20、F-21、F-22、F-23、F-24、F-25｜共用程式
# 功能 F-29、S-15｜共用程式
def allowed(user, key):
    """這個人現在可不可以做這件事。主任、副主任、管理員一律可以；其他科辦帳號看開關；非科辦帳號不可以。"""
    if user is None:
        return False
    if user.role == "admin" or staff_roles.is_chief(user):
        return True
    if not staff_roles.is_staff(user):
        return False
    row = _row(key)
    return not (row and row.value == "0")


# 讀寫的資料表：系統設定
# 功能 C-28、F-11、F-13、F-22、F-23、F-25、F-29｜共用程式
def require(user, key):
    """後端強制檢查：沒有權限就 403（不能只靠藏按鈕）。"""
    if not allowed(user, key):
        deny(user, key)


# 讀寫的資料表：系統設定
def deny(user, key):
    """一律 403。科辦帳號是因為主任把這個開關關掉才被擋的，錯誤頁寫明「找主任」（12-28 大測試 F-03：
    原本寫「請洽系統管理員」，但開關是主任管的，管理員處理不了）。其他原因照舊顯示通用說明。"""
    if staff_roles.is_staff(user) and not staff_roles.is_chief(user):
        row = _row(key)
        if row and row.value == "0":
            abort(403, description=DENIED_TEXT)
    abort(403)


# 讀寫的資料表：操作稽核紀錄、系統設定
# 功能 F-26｜共用程式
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
        db.session.add(AuditLog(user_id=actor.id, action="staff.assistant_permission", target_type="system_setting",
                                detail_json={"key": key, "label": item["label"], "from": current[key], "to": bool(wanted[key])}))
        changed.append(item["label"])
    return changed
