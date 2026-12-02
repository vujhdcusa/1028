"""證明書範本（2026-11-30 使用者決定）：每一種證明書分類一份範本，主任或系統管理員可以改文字、新增分類。

- 一份範本：分類名稱、標題（例如「電腦教室維修人員證明」，畫面上自動加「書」）、內文句型、結語。
  句型可用替換欄位 {學號} {姓名} {學年度} {學期} {職務} {課名}。
- 內建分類（不能刪、不能停用，只能改文字）：電腦教室維修、證照輔導課助理（TA）、服務、課程 TA、其他職務（自填）。
  課程 TA、服務也是學生自己申請時用的（學生申請規則不變）。
- 新增的分類可以停用（不刪除）：停用後開立選單不再出現，已開的照樣顯示與驗證。
- 改了範本只影響之後新開的證明書；已建立的證明書內文存在 award_certificates.body，不跟著變（驗證時對得上）。
- 存在 system_settings（不加資料表、不做資料庫遷移）：每個欄位一筆，鍵是 cert_tpl.<代碼>.<欄位>
  （value 欄位最多 255 字，所以不整包存 JSON）；新增分類的代碼清單存在 cert_tpl._custom。
- 每次修改、新增、停用都寫操作紀錄。
"""
import re

from app.extensions import db

PLACEHOLDERS = ("學號", "姓名", "學年度", "學期", "職務", "課名")
FIELDS = ("name", "title", "body", "closing")
LIMITS = {"name": 20, "title": 30, "body": 200, "closing": 40}
LABELS = {"name": "分類名稱", "title": "標題", "body": "內文句型", "closing": "結語"}
PREFIX = "cert_tpl."
CUSTOM_KEY = "cert_tpl._custom"
WHO = "本校五專資訊管理科 {學號} {姓名} 同學於 {學年度} 學年度第 {學期} 學期"
CLOSING = "認真負責、表現卓越。"

BUILTIN = {
    "lab_maintenance": {"name": "電腦教室維修", "title": "電腦教室維修人員證明",
                        "body": WHO + "擔任資訊管理科電腦教室維修人員", "closing": CLOSING},
    "cert_tutor": {"name": "證照輔導課助理（TA）", "title": "證照輔導課助理證明",
                   "body": WHO + "擔任資訊管理科「{課名}」證照輔導課助理", "closing": CLOSING},
    "service": {"name": "服務", "title": "服務證明", "body": WHO + "{職務}", "closing": CLOSING},
    "ta": {"name": "課程 TA", "title": "TA 證明", "body": WHO + "擔任資訊管理科「{課名}」課程 TA", "closing": CLOSING},
    "other": {"name": "其他職務（自填）", "title": "{職務}證明", "body": WHO + "擔任資訊管理科{職務}", "closing": CLOSING},
}
# 舊的兩種（科學會證明、批量開的活動證明）不用範本，照舊用獎狀外框
LEGACY = {"club": "科學會證明", "activity": "活動證明"}
FIELD_HINTS = {"service": "事由，例如：協助資管科課輔班擔任小老師（會接在學期後面）",
               "other": "職務名稱，例如：課輔小老師（標題會變成「課輔小老師證明書」）"}


# 功能 F-04、F-05、F-06、F-07｜共用程式
class TemplateError(ValueError):
    """範本內容不合格；訊息直接給主任看。"""


def _settings():
    from app.models import SystemSetting
    return {row.key: row.value for row in SystemSetting.query.filter(SystemSetting.key.like(PREFIX + "%")).all()}


def _custom_codes(settings):
    raw = settings.get(CUSTOM_KEY, "")
    return [code for code in raw.split(",") if code]


# 功能 F-04、F-05、F-06、F-07｜共用程式
def used_fields(template):
    """範本用到哪些替換欄位（決定開立時要填課名或職務）。"""
    text = f"{template['title']} {template['body']}"
    return [name for name in PLACEHOLDERS if "{" + name + "}" in text]


def _build(code, settings, base=None):
    base = base or {}
    item = {field: settings.get(f"{PREFIX}{code}.{field}", base.get(field, "")) for field in FIELDS}
    item.update(code=code, builtin=code in BUILTIN,
                active=code in BUILTIN or settings.get(f"{PREFIX}{code}.active", "1") == "1")
    item["fields"] = used_fields(item)
    item["hint"] = FIELD_HINTS.get(code, "")
    return item


# 列出全部電子獎狀樣板（內建加自訂）
# 讀寫的資料表：系統設定
# 功能 F-05、F-06、F-07｜共用程式
def all_templates():
    settings = _settings()
    items = [_build(code, settings, base) for code, base in BUILTIN.items()]
    items += [_build(code, settings) for code in _custom_codes(settings)]
    return items


# 依代碼取出一個電子獎狀樣板
# 讀寫的資料表：系統設定
# 功能 F-04、F-05、F-06、F-07｜共用程式
def get(code):
    settings = _settings()
    if code in BUILTIN:
        return _build(code, settings, BUILTIN[code])
    if code in _custom_codes(settings):
        return _build(code, settings)
    return None


# 讀寫的資料表：系統設定
# 功能 F-05、F-07｜共用程式
def issue_choices():
    """科辦開立、批次開立選單：啟用中的分類。"""
    return [item for item in all_templates() if item["active"]]


# 讀寫的資料表：系統設定
# 功能 F-04｜共用程式
def is_template_kind(kind):
    return kind in BUILTIN or (kind or "").startswith("c") and get(kind) is not None


# 讀寫的資料表：系統設定
def kind_label(kind):
    """清單上顯示的類別名稱。"""
    if kind in LEGACY:
        return LEGACY[kind]
    item = get(kind)
    if not item:
        return kind
    return item["title"].replace("{職務}", "其他職務") if "{職務}" in item["title"] else item["title"]


# ---------- 套用範本 ----------

def _fill(text, values):
    if not values.get("學年度"):
        text = re.sub(r"於\s*\{學年度\}\s*學年度\s*(第\s*\{學期\}\s*學期)?", "", text)
    elif not values.get("學期"):
        text = re.sub(r"第\s*\{學期\}\s*學期", "", text)
    for name in PLACEHOLDERS:
        text = text.replace("{" + name + "}", str(values.get(name) or ""))
    return text


# 讀寫的資料表：系統設定
# 功能 F-04、F-05、F-07｜共用程式
def render(code, values):
    """回傳 (標題, 內文)。values 的鍵是替換欄位名稱（學號、姓名…）。"""
    item = get(code)
    if not item:
        raise TemplateError("找不到這種證明書。")
    title = _fill(item["title"], values).strip()[:50] or "證明"
    body = _fill(item["body"], values).strip().rstrip("，,。 ")
    closing = item["closing"].strip()
    if closing and not closing.endswith(("。", "！")):
        closing += "。"
    return title, (f"{body}，{closing}" if closing else f"{body}。")


# ---------- 修改、新增、停用 ----------

def _clean(data):
    cleaned = {}
    for field in FIELDS:
        value = re.sub(r"\s+", " ", (data.get(field) or "")).strip()
        if not value and field != "closing":
            raise TemplateError(f"請填寫{LABELS[field]}。")
        if len(value) > LIMITS[field]:
            raise TemplateError(f"{LABELS[field]}最多 {LIMITS[field]} 字。")
        unknown = [name for name in re.findall(r"\{([^{}]*)\}", value) if name not in PLACEHOLDERS]
        if unknown:
            raise TemplateError(f"{LABELS[field]}裡的「{{{unknown[0]}}}」不是可用的替換欄位；"
                                f"可用：{'、'.join('{' + name + '}' for name in PLACEHOLDERS)}。")
        cleaned[field] = value
    if "{姓名}" not in cleaned["body"]:
        raise TemplateError("內文句型一定要有 {姓名}。")
    return cleaned


def _put(key, value, user):
    from app.models import SystemSetting
    row = SystemSetting.query.filter_by(key=key).first()
    if row is None:
        db.session.add(SystemSetting(key=key, value=value, updated_by_id=user.id if user else None))
    else:
        row.value = value
        row.updated_by_id = user.id if user else None


# 讀寫的資料表：操作稽核紀錄、系統設定
# 功能 F-06｜共用程式
def save(code, data, user):
    """修改一種分類的文字（呼叫端負責 commit）。"""
    from app.services import audit_service
    before = get(code)
    if not before:
        raise TemplateError("找不到這種證明書。")
    cleaned = _clean(data)
    for field, value in cleaned.items():
        _put(f"{PREFIX}{code}.{field}", value, user)
    changed = {field: cleaned[field] for field in FIELDS if cleaned[field] != before[field]}
    audit_service.record(user, "certificate.template_update", "system_setting", None,
                         {"kind": code, "changed": changed})
    return get(code)


# 讀寫的資料表：操作稽核紀錄、系統設定
# 功能 F-06｜共用程式
def create(data, user):
    """新增一種證明書分類，回傳代碼（c1、c2…）。"""
    from app.services import audit_service
    cleaned = _clean(data)
    settings = _settings()
    codes = _custom_codes(settings)
    if any(item["name"] == cleaned["name"] for item in all_templates()):
        raise TemplateError("已經有同名的分類。")
    number = max([int(code[1:]) for code in codes if code[1:].isdigit()] + [0]) + 1
    code = f"c{number}"
    for field, value in cleaned.items():
        _put(f"{PREFIX}{code}.{field}", value, user)
    _put(f"{PREFIX}{code}.active", "1", user)
    _put(CUSTOM_KEY, ",".join(codes + [code]), user)
    audit_service.record(user, "certificate.template_create", "system_setting", None, {"kind": code, **cleaned})
    return code


# 讀寫的資料表：操作稽核紀錄、系統設定
# 功能 F-06｜共用程式
def set_active(code, active, user):
    """停用或重新啟用新增的分類；內建的不能停用。"""
    from app.services import audit_service
    item = get(code)
    if not item:
        raise TemplateError("找不到這種證明書。")
    if item["builtin"]:
        raise TemplateError("內建的證明書不能停用，只能改文字。")
    _put(f"{PREFIX}{code}.active", "1" if active else "0", user)
    audit_service.record(user, "certificate.template_active", "system_setting", None,
                         {"kind": code, "active": bool(active)})
