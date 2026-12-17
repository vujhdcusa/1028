"""校系備審要求：把種子資料（CSV）匯入資料庫。

這是「二技招生資料 Agent」的第一階段：先由管理者手動建立資料。
之後 Agent 擷取的資料會寫進同一組資料表，只是 data_origin 改為 agent、status 先是 candidate。
"""

import csv
from pathlib import Path

from app.extensions import db
from app.models import AdmissionProgram, AdmissionRequirementItem
from app.services.admission_sample import SEED_FILE

# CSV「對應資料類別」欄的中文名稱 → 系統類別代碼
CATEGORY_NAME_TO_KEY = {
    "成績與學分": "grades",
    "證照": "credential",
    "活動": "activity",
    "競賽": "competition",
    "服務學習": "service",
    "幹部經歷": "leadership",
    "自傳與讀書計畫": "autobiography",
    "專題作品": "project",
}

MAPPING_STATUS = {"確定": "confirmed", "待確認": "pending"}


# 功能 A-06｜共用程式
def parse_highlights(text):
    """CSV「重點提醒」欄：多條用「｜」分開，每條結尾可附「（第N頁）」。回傳 [{"text", "page"}] 或 None。

    12-02 技優 116 更新：開頭是「【提醒】」的一條是給學生的版本提醒（kind="notice"，卡片與還缺什麼頁另外顯示）；
    「【改為 299022】」同樣是提醒，另外記下 116 學年度接替的志願代碼（replaced_by），新版公布後舊版就不再列給學生選。
    """
    import re
    result = []
    for part in (text or "").split("｜"):
        part = part.strip()
        if not part:
            continue
        extra = {}
        marker = re.match(r"【(提醒|改為\s*(\S+?))】", part)
        if marker:
            extra = {"kind": "notice"}
            if marker.group(2):
                extra["replaced_by"] = marker.group(2)
            part = part[marker.end():].strip()
        match = re.search(r"（(第[^）]*頁)）$", part)
        result.append({"text": part[:match.start()].strip() if match else part, "page": match.group(1) if match else "",
                       **extra})
    return result or None


# 很多功能都會用到（共 39 個功能），改這裡會影響全站，改之前先跑完整測試
def program_notices(program):
    """校系的版本提醒（例如 116 簡章找不到這個校系）；沒有就回傳空串列。
    全站就是用這一學年度時，「隔年簡章找不到」的提醒用不到，不顯示。"""
    from app.services import admission_year
    if admission_year.active() == program.admission_year:
        return []
    return _notices(program)


def shown_highlights(program):
    """給學生看、印進備審的簡章重點；用不到的版本提醒拿掉。"""
    hidden = [] if program_notices(program) else _notices(program)
    return [h for h in program.highlights or [] if h not in hidden]


def _notices(program):
    return [h for h in (program.highlights or []) if isinstance(h, dict) and h.get("kind") == "notice"]


def replaced_by(program):
    return {h["replaced_by"] for h in _notices(program) if h.get("replaced_by")}


def _category_keys(text):
    names = [name.strip() for name in (text or "").replace("、", "；").split("；") if name.strip()]
    unknown = [name for name in names if name not in CATEGORY_NAME_TO_KEY]
    if unknown:
        raise ValueError(f"無法辨識的資料類別：{'、'.join(unknown)}")
    return ",".join(CATEGORY_NAME_TO_KEY[name] for name in names)


# 讀寫的資料表：招生規則版本、招生規則項目
# 功能 A-06｜共用程式
def import_seed_programs(path=SEED_FILE, status="published"):
    """匯入 CSV；已存在的志願（同代碼、同學年度）會略過。回傳新增的志願數。"""
    rows = []
    with open(Path(path), encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))

    created = 0
    programs = {}
    for row in rows:
        key = (row["志願代碼"], int(row["學年度"]))
        if key not in programs:
            existing = AdmissionProgram.query.filter_by(program_code=key[0], admission_year=key[1]).first()
            if existing:
                programs[key] = None
                continue
            program = AdmissionProgram(
                program_code=key[0],
                admission_year=key[1],
                school_name=row["學校"],
                department_name=row["科系"],
                admission_category=row["招生類別"] or None,
                source_note=row["資料來源"] or None,
                source_url=row.get("來源網址") or None,
                status=status,
                highlights=parse_highlights(row.get("重點提醒")),
                data_origin="manual",
            )
            db.session.add(program)
            programs[key] = program
            created += 1
        program = programs[key]
        if program is None:
            continue
        if not program.highlights and row.get("重點提醒"):
            program.highlights = parse_highlights(row["重點提醒"])
        program.items.append(AdmissionRequirementItem(
            source_item_name=row["原始項目名稱"],
            weight_percent=int(row["加權百分比"]),
            mapped_categories=_category_keys(row["對應資料類別"]),
            mapping_status=MAPPING_STATUS.get(row["對應狀態"], "pending"),
            requirement=row.get("要求說明") or None,
            sort_order=len(program.items),
        ))
    db.session.commit()
    return created


# 讀寫的資料表：招生規則版本
# 功能 A-06｜共用程式
def refresh_seed_details(path=SEED_FILE):
    """種子資料核對過官方簡章後，更新已經匯入的人工校系（2026-11-10）。

    只做「補」與「升級」：補上空白的說明與來源網址；CSV 標「確定」而資料庫還是「待確認」的項目，
    改成 CSV 的資料類別並標為確定。管理員已經標確定的項目不動。回傳更新的項目數。
    """
    with open(Path(path), encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    updated = 0
    noticed = set()
    for row in rows:
        program = AdmissionProgram.query.filter_by(program_code=row["志願代碼"], admission_year=int(row["學年度"]),
                                                   data_origin="manual").first()
        if program is None:
            continue
        if program.id not in noticed:
            # 12-02：版本提醒（【提醒】／【改為】）就算校系已經有重點提醒，也要補在最前面
            noticed.add(program.id)
            have = {h.get("text") for h in program.highlights or []}
            missing = [h for h in parse_highlights(row.get("重點提醒")) or []
                       if h.get("kind") == "notice" and h["text"] not in have]
            if missing:
                program.highlights = missing + list(program.highlights or [])
                updated += 1
        item = next((i for i in program.items if i.source_item_name == row["原始項目名稱"]), None)
        if item is None:
            continue
        touched = False
        if row.get("來源網址") and not program.source_url:
            program.source_url = row["來源網址"]
            program.source_note = row["資料來源"] or program.source_note
        if row.get("重點提醒") and not program.highlights:
            program.highlights = parse_highlights(row["重點提醒"])
            updated += 1
        if row.get("要求說明") and not item.requirement:
            item.requirement = row["要求說明"]
            touched = True
        if row["對應狀態"] == "確定" and item.mapping_status != "confirmed":
            item.mapped_categories = _category_keys(row["對應資料類別"])
            item.mapping_status = "confirmed"
            touched = True
        updated += touched
    db.session.commit()
    return updated


# 讀寫的資料表：招生規則版本
# 很多功能都會用到（共 39 個功能），改這裡會影響全站，改之前先跑完整測試
def published_programs():
    """學生可以選的校系：同一個志願代碼只顯示最新學年度的正式版。

    12-02：新學年度的志願代碼重新編過時，舊版在重點提醒寫「【改為 新代碼】」；新代碼有較新學年度的正式版，
    舊版就和同代碼的舊版一樣不再列給學生選（資料與學生既有目標都保留，目標會顯示在「舊學年度」）。
    """
    programs = (AdmissionProgram.query.filter_by(status="published")
                .order_by(AdmissionProgram.admission_year.desc(), AdmissionProgram.program_code).all())
    from app.services import admission_year
    year = admission_year.active()
    if year:                                  # 12-17：管理員指定學年度時，只給那一年的
        return sorted(admission_year.for_year(programs, year), key=lambda p: (-p.admission_year, p.program_code))
    latest_year = {}
    for program in programs:
        latest_year.setdefault(program.program_code, program.admission_year)
    newest = {}
    for program in programs:
        if any(latest_year.get(code, 0) > program.admission_year for code in replaced_by(program)):
            continue
        newest.setdefault(program.program_code, program)
    return sorted(newest.values(), key=lambda p: (-p.admission_year, p.program_code))
