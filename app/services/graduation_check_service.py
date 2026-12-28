"""畢業門檻檢核（只提醒，不自動判定畢業）。

依據（來源見 app/content/knowledge/graduation-requirements.md）：
- 證照：資訊管理科學生畢業門檻實施要點（113.03.27 修訂，109 學年度（含）以後入學適用）。
  至少 3 張專業證照；中文或英文輸入證照至多採計 1 張。
- 學分：各屆五專修業科目表的「總畢業學分數需修滿 220 學分（必修 181 分，選修 39 學分）」。
  已核對 109～114 學年度入學（11-30 從官網下載）；其他屆別標「待確認」，不硬判。

只用學生已確認、而且及格的成績與證照；草稿與未確認的資料不算。
"""

from datetime import date
import unicodedata

from app.models import (CredentialRecord, LearningCourseRecord, SourceDocument, SystemSetting,
                        TransferCreditRecord)
from app.services import read_once, upkeep_values
from app.services.eligibility_service import load_curriculum, normalize_course_name

# 證照張數分入學年度，由管理員在「規則與年度資料」頁維護，預設值在 upkeep_values.CERTIFICATE_DEFAULT
NEEDS_CHECK = "needs_check"

# 實施要點第五點：丙級、乙級可採計的證照（名稱用字串比對，先去掉空白與括號）。
PROFICIENCY_CERTIFICATES = {
    "丙級": ("電腦軟體應用", "網頁設計", "電腦硬體裝修", "電腦軟體設計", "會計事務-資訊項", "會計事務-人工項"),
    "乙級": ("軟體應用", "軟體設計", "會計事務"),
}
INPUT_CERTIFICATE_WORDS = ("中文輸入", "英文輸入")

# 各屆總學分（總學分, 必修, 選修）。只列已核對過修業科目表的屆別。
# 2026-11-30：從資管科官網「修業科目表」頁（https://im.ukn.edu.tw/p/405-1028-609,c82.php）下載 109～114 學年度入學的 PDF，
# 六份都寫「總畢業學分數需修滿 220 學分（必修 181 學分，選修 39 學分）」。115 學年度官網還沒放。
CREDIT_RULES = {
    year: {"total": 220, "required": 181, "elective": 39, "source": f"{year} 學年度入學五專修業科目表"}
    for year in (109, 110, 111, 112, 113, 114)
}

# 讀寫的資料表：課程規劃版本
# 功能 C-06、C-11、C-15、F-17、F-19、F-20、F-23、F-24、F-25、F-28、S-22、T-02｜共用程式
# 功能 T-03、T-04、T-05、T-06、T-07、T-09、T-10、T-12、T-23｜共用程式
def credit_rule(year):
    """該入學年度的總學分規則：管理員確認過的修業科目表版本優先（11-09 代理），沒有就用上面核對過的常數。"""
    from app.services.curriculum_agent_service import credit_rule as published_rule
    return published_rule(year) or CREDIT_RULES.get(year)


# 修業科目表的「科目類別」歸為必修或選修。校外實習、微學分歸入選修，這是依科目表排列的判斷，待科辦確認。
REQUIRED_CATEGORIES = ("校定必修", "院定必修", "一般科目必修", "進階分類通識", "通識選修", "專業必修")  # 通識選修：110 以前入學才有，計入必修
ELECTIVE_CATEGORIES = ("專業選修", "校外實習", "微學分")


_DASHES = str.maketrans({char: "-" for char in "－‐‑‒–—―─━"})


def _squash(text):
    # 12-02 夜：OCR 與學生打字常把「-」寫成 – — ─ 等破折號，或打成全形英數；先統一（NFKC）再比對，原本只認 - 和 －
    text = unicodedata.normalize("NFKC", text or "").translate(_DASHES)
    return text.replace(" ", "").replace("　", "").replace("(", "（").replace(")", "）")


# 功能 C-06、C-11、C-15、F-17、F-19、F-20、F-23、F-24、F-25、F-28、S-22、T-02｜共用程式
# 功能 T-03、T-04、T-05、T-06、T-07、T-09、T-10、T-12、T-23｜共用程式
def classify_credential(record):
    """回傳 "輸入"、"丙級"、"乙級" 或 None（不在實施要點採計範圍）。"""
    name = _squash(record.credential_name)
    level = _squash(record.level)
    if any(word in name for word in INPUT_CERTIFICATE_WORDS):
        return "輸入"
    if "丙級" in level or "丙級" in name:
        levels = ("丙級",)
    elif "乙級" in level or "乙級" in name:
        levels = ("乙級",)
    else:
        return None
    for lvl in levels:
        if any(item in name for item in PROFICIENCY_CERTIFICATES[lvl]):
            return lvl
    return None


def _certificate_label(record):
    """畫面顯示用：名稱沒寫級別時補上（OCR 讀到的名稱常不含乙級／丙級）。"""
    name = record.credential_name or ""
    level = (record.level or "").strip()
    if level and level not in name:
        return f"{name} {level}"
    return name


def _admission_year(student):
    profile = student.student_profile
    return profile.admission_year if profile else None


# 讀寫的資料表：證照成果、系統設定
# 功能 C-06、C-11、C-15、F-17、F-19、F-20、F-23、F-24、F-25、F-28、S-22、T-02｜共用程式
# 功能 T-03、T-04、T-05、T-06、T-07、T-09、T-10、T-12、T-23｜共用程式
def certificate_status(student):
    records = (CredentialRecord.query
               .filter_by(student_id=student.id, confirmation_status="confirmed")
               .order_by(CredentialRecord.id).all())
    rule = upkeep_values.certificate_rule(_admission_year(student))
    counted, unmatched, input_count = [], [], 0
    for record in records:
        kind = classify_credential(record)
        if kind is None:
            unmatched.append(record.credential_name)
        elif kind == "輸入":
            input_count += 1
            if input_count <= rule["input_limit"]:
                counted.append(_certificate_label(record))
        else:
            counted.append(_certificate_label(record))
    notes = []
    if input_count > rule["input_limit"]:
        notes.append(f"中（英）文輸入證照至多採計 {rule['input_limit']} 張，其餘不計入。")
    if unmatched:
        notes.append(f"這些證照不在實施要點採計範圍，請科辦確認：{'、'.join(unmatched)}。")
    missing = max(rule["minimum"] - len(counted), 0)
    status = "ok" if missing == 0 else "short"
    return {"status": status, "counted": counted, "counted_count": len(counted),
            "needed": rule["minimum"], "missing": missing, "notes": notes,
            "input_limit": rule["input_limit"], "basis": rule["basis"]}


SEMESTER_WORDS = {
    "上": "上", "一": "上", "1": "上", "上學期": "上", "第一學期": "上", "第1學期": "上",
    "下": "下", "二": "下", "2": "下", "下學期": "下", "第二學期": "下", "第2學期": "下",
}


# 功能 C-06、C-11、C-15、F-17、F-19、F-20、F-23、F-24、F-25、F-28、S-22、S-31｜共用程式
# 功能 T-02、T-03、T-04、T-05、T-06、T-07、T-09、T-10、T-12、T-23｜共用程式
def normalize_semester(value):
    """學期統一成「上」「下」。成績單印「一」「二」、辨識送來「第一學期」都換掉；寒修等其他字原樣保留。

    2026-11-14 假學生實測（B25）：辨識的「第一學期」原字存進資料庫，畢業門檻只認「上／下」。
    """
    text = str(value or "").strip()
    return SEMESTER_WORDS.get(text, text or None)


# 功能 C-06、C-11、C-15、F-17、F-19、F-20、F-23、F-24、F-25、F-28、S-22、S-31｜共用程式
# 功能 T-02、T-03、T-04、T-05、T-06、T-07、T-09、T-10、T-12、T-23｜共用程式
def course_term_key(course, admission_year=None):
    """同一門課的辨識鍵：（年級, 學期, 正規化課名, 暑修／寒修）；沒有年級或學期時回傳 None（無法判斷是否重複）。
    暑修、寒修和原本那次分開算（12-20 走查：成績單同一學期有原修 58 分和暑修 85 分，原本會互相蓋掉，及格變不及格）。

    成績紀錄的學年欄位有時存年級（1～5），有時存民國學年度，有入學年度時一律換成年級。
    """
    year = course.year_for_placement
    if year is not None and year > 5 and admission_year:
        year = year - admission_year + 1
    semester = normalize_semester(course.semester)
    if year is None or not semester:
        return None
    return (year, semester, normalize_course_name(course.course_name), course.makeup_season or None)


# 功能 C-06、C-11、C-15、F-17、F-19、F-20、F-23、F-24、F-25、F-28、S-22、T-02｜共用程式
# 功能 T-03、T-04、T-05、T-06、T-07、T-09、T-10、T-12、T-23｜共用程式
def unique_courses(courses, admission_year=None):
    """重複上傳成績單時，同一學期的同一門課只留最後一筆；回傳（課程清單, 被略過的重複課名）。"""
    latest = {}
    for course in courses:
        key = course_term_key(course, admission_year)
        latest[key if key is not None else ("id", course.id)] = course
    kept = sorted(latest.values(), key=lambda c: c.id)
    kept_ids = {c.id for c in kept}
    duplicates = []
    for course in courses:
        if course.id not in kept_ids and course.course_name not in duplicates:
            duplicates.append(course.course_name)
    return kept, duplicates


def _confirmed_courses(student):
    profile = student.student_profile
    courses = (LearningCourseRecord.query
               .filter_by(student_id=student.id, confirmation_status="confirmed")
               .order_by(LearningCourseRecord.id).all())
    return unique_courses(courses, profile.admission_year if profile else None)


TERM_LABELS = [f"專{'一二三四五'[grade - 1]}{semester}" for grade in range(1, 6) for semester in ("上", "下")]


# 讀寫的資料表：課程與成績紀錄
# 功能 S-22｜共用程式
def credits_by_term(student):
    """畢業門檻折線圖用（12-01）：專一上到專五下，每學期結束時累積的及格學分。
    只數已確認、及格的課；同一學期同一門課只算一次。看不出是哪個學期的課併進最後一個有資料的學期。"""
    profile = student.student_profile
    admission_year = profile.admission_year if profile else None
    courses, _ = _confirmed_courses(student)
    per_term = [0] * len(TERM_LABELS)
    unplaced = 0
    for course in courses:
        if course.acquisition_status != "passed":
            continue
        key = course_term_key(course, admission_year)
        credits = course.credits or 0
        if key is None or not 1 <= key[0] <= 5 or key[1] not in ("上", "下"):
            unplaced += credits
            continue
        per_term[(key[0] - 1) * 2 + (0 if key[1] == "上" else 1)] += credits
    if unplaced:
        last = max((i for i, value in enumerate(per_term) if value), default=0)
        per_term[last] += unplaced
    total, cumulative = 0, []
    for value in per_term:
        total += value
        cumulative.append(total)
    return [{"label": label, "earned": earned} for label, earned in zip(TERM_LABELS, cumulative)]


# 讀寫的資料表：課程規劃版本、課程與成績紀錄
# 功能 C-06、C-11、C-15、F-17、F-19、F-20、F-23、F-24、F-25、F-28、S-22、T-02｜共用程式
# 功能 T-03、T-04、T-05、T-06、T-07、T-09、T-10、T-12、T-23｜共用程式
def credit_status(student, curriculum=None):
    profile = student.student_profile
    year = profile.admission_year if profile else None
    rule = credit_rule(year)
    curriculum = load_curriculum() if curriculum is None else curriculum
    table = curriculum.get(year)
    if rule is None or table is None:
        return {"status": NEEDS_CHECK, "admission_year": year, "earned": None,
                "reason": f"尚未核對 {year} 學年度入學的修業科目表，總學分與必修、選修學分待確認。"}

    courses, duplicates = _confirmed_courses(student)
    required = elective = 0
    unmatched = []
    unknown = []  # 連其他入學年度的科目表都沒有同名科目（11-09 使用者決定：只提醒，不推算替代課程）
    for course in courses:
        if course.acquisition_status != "passed":
            continue
        entry = table.get(normalize_course_name(course.course_name))
        credits = course.credits or 0
        if entry is None:
            unmatched.append(course.course_name)
            key = normalize_course_name(course.course_name)
            if not any(key in other for other_year, other in curriculum.items() if other_year != year and other):
                unknown.append(course.course_name)
            # 課名對不到科目表時，用成績單「選課別」的必／選先算進學分，數字才不會卡住；仍列在待科辦確認
            if course.course_mark == "必":
                required += credits
            elif course.course_mark == "選":
                elective += credits
        elif entry["category"] in REQUIRED_CATEGORIES:
            required += credits
        elif entry["category"] in ELECTIVE_CATEGORIES:
            elective += credits
    total = required + elective
    short_required = max(rule["required"] - required, 0)
    short_elective = max(rule["elective"] - elective, 0)
    short_total = max(rule["total"] - total, 0)
    earned = {"required": required, "elective": elective, "total": total}
    gaps = {"required": short_required, "elective": short_elective, "total": short_total}
    if unmatched:
        status = NEEDS_CHECK
        reason = f"有 {len(unmatched)} 門課對不到科目表，請科辦確認：{'、'.join(unmatched)}。"
    elif short_required == 0 and short_elective == 0:
        status, reason = "ok", ""
    else:
        status, reason = "short", "尚未達到科目表規定的學分。"
    return {"status": status, "admission_year": year, "source": rule["source"],
            "earned": earned, "needed": {"required": rule["required"], "elective": rule["elective"],
                                         "total": rule["total"]},
            "gaps": gaps, "unmatched": unmatched, "unknown": unknown, "duplicates": duplicates, "reason": reason}


UNKNOWN_COURSE_TEXT = "這門課在系統中找不到對應科目，請詢問班導與科辦"


# 功能 C-11、C-15、F-17、F-19、F-20、F-23、F-24、F-25、F-28、S-22、T-02、T-03｜共用程式
# 功能 T-04、T-05、T-06、T-07、T-09、T-10、T-12、T-23｜共用程式
def unmatched_detail(credits):
    """對不到科目表的課怎麼說：任何一年的科目表都沒有的，請學生詢問班導與科辦；
    只有其他入學年度才有的，請科辦確認。系統不自動找替代課程。"""
    unknown = credits.get("unknown") or []
    others = [name for name in credits["unmatched"] if name not in unknown]
    parts = []
    if unknown:
        parts.append(f"{UNKNOWN_COURSE_TEXT}：{'、'.join(unknown)}。")
    if others:
        parts.append(f"這些課只出現在其他入學年度的修業科目表，請科辦確認：{'、'.join(others)}。")
    return "學分無法判斷。" + "".join(parts)


# 讀寫的資料表：證照成果、課程規劃版本、課程與成績紀錄
# 功能 S-22｜共用程式
def evaluate(student, curriculum=None):
    """畢業門檻提醒：證照與學分兩部分；任一部分待確認或不足，整體就不是通過。"""
    certificates = certificate_status(student)
    credits = credit_status(student, curriculum=curriculum)
    if credits["status"] == NEEDS_CHECK:
        overall = NEEDS_CHECK
    elif certificates["status"] == "ok" and credits["status"] == "ok":
        overall = "ok"
    else:
        overall = "short"
    return {"status": overall, "certificates": certificates, "credits": credits,
            "note": "僅供提醒，本系統只幫你先對照。正式畢業資格審查由教務處負責（專四下、專五上教務處會請學生填寫自評表），以學校審核結果為準。"}


# 讀寫的資料表：證照成果、課程規劃版本、課程與成績紀錄
# 功能 C-06｜共用程式
def summary_lines(student):
    """畢業門檻現況的幾行文字，小助手直接回答與交給 AI 的「你的資料」都用這一份（12-01 小助手答錯缺口）。
    回傳 (入學學年度或 None, [每一行])。"""
    certificates = certificate_status(student)
    credits = credit_status(student)
    lines = []
    if certificates["missing"]:
        lines.append(f"證照：已採計 {certificates['counted_count']}／{certificates['needed']} 張，還差 {certificates['missing']} 張。")
    else:
        lines.append(f"證照：已採計 {certificates['counted_count']} 張，達到 {certificates['needed']} 張的門檻。")
    if credits.get("earned") is None:
        lines.append(credits.get("reason") or "學分：你那一屆的修業科目表還沒核對，請洽導師或科辦。")
    else:
        for key, name in (("required", "必修"), ("elective", "選修"), ("total", "總學分")):
            earned, needed, gap = credits["earned"][key], credits["needed"][key], credits["gaps"][key]
            lines.append(f"{name}：{earned}／{needed} 學分" + (f"，還差 {gap} 學分。" if gap else "，已達成。"))
        if credits.get("unmatched"):
            lines.append(f"另有 {len(credits['unmatched'])} 門課對不到科目表，要請科辦確認。")
    return credits.get("admission_year"), lines


# ---- 判斷結果：階段、資料是否足夠、規則（spec 4.2、5.2）----
MAX_CREDITS_PER_TERM_SENIOR = 28  # 專五每學期最高修習學分
TOTAL_TERMS = 10
TODAY_SETTING_KEY = "graduation_check_today"
ITEMS = ("certificates", "required_credits", "elective_credits", "total_credits")
RESULTS = ("met", "gap", "insufficient_data", "transfer_pending", "rule_unverified", "progress")
CERTIFICATE_BASIS = upkeep_values.CERTIFICATE_DEFAULT["basis"]  # 補救方式引用的規定；各入學年度的依據看 certificate_status()["basis"]
# 證照檔案還在處理或等待學生確認的狀態（見 student.py 上傳／確認流程與 ocr_queue）
PENDING_DOCUMENT_STATUSES = ("uploaded", "queued", "processing", "extracted")
_CREDIT_ITEM_KEYS = {"required_credits": "required", "elective_credits": "elective", "total_credits": "total"}


# 功能 C-11、C-15、F-17、F-19、F-20、F-23、F-24、F-25、F-28、S-15、S-20、S-21｜共用程式
# 功能 S-22、T-02、T-03、T-04、T-05、T-06、T-07、T-09、T-10、T-12、T-23｜共用程式
def academic_term(today):
    """回傳（民國學年度, "上"|"下"）。8/1 起是新學年上學期，2/1 起是下學期。"""
    if today.month >= 8:
        return today.year - 1911, "上"
    return today.year - 1912, "上" if today.month == 1 else "下"


# 讀寫的資料表：系統設定
# 功能 C-11、C-15、F-17、F-19、F-20、F-23、F-24、F-25、F-28、S-15、S-20、S-21｜共用程式
# 功能 S-22、T-02、T-03、T-04、T-05、T-06、T-07、T-09、T-10、T-12、T-23｜共用程式
def check_today():
    """檢核用的「今天」：系統設定有 graduation_check_today（ISO 日期）就用它，否則用今天。"""
    return read_once.get("check_today", _read_check_today)


def _read_check_today():
    setting = SystemSetting.query.filter_by(key=TODAY_SETTING_KEY).first()
    if setting and setting.value:
        try:
            return date.fromisoformat(setting.value.strip())
        except ValueError:
            pass
    return date.today()


# 功能 C-11、C-15、F-17、F-19、F-20、F-23、F-24、F-25、F-28、S-22、T-02、T-03｜共用程式
# 功能 T-04、T-05、T-06、T-07、T-09、T-10、T-12、T-23｜共用程式
def student_stage(admission_year, today):
    """學生目前的階段。formal 為專四下（含）以後；ended_terms 是入學後、目前學期之前的所有學期。"""
    year, semester = academic_term(today)
    if admission_year is None or year < admission_year:
        return {"grade": None, "semester": semester, "formal": False, "ended_terms": [],
                "remaining_terms": TOTAL_TERMS}
    index = (year - admission_year) * 2 + (0 if semester == "上" else 1)
    ended = [(admission_year + i // 2, "上" if i % 2 == 0 else "下") for i in range(index)]
    grade = year - admission_year + 1
    formal = grade > 4 or (grade == 4 and semester == "下")
    return {"grade": grade, "semester": semester, "formal": formal, "ended_terms": ended,
            "remaining_terms": max(TOTAL_TERMS - len(ended), 0)}


def _item(result, amount=None, unit="學分", detail="", basis="", failed_required=None, missing_terms=None):
    return {"result": result, "amount": amount, "unit": unit, "detail": detail, "basis": basis,
            "failed_required": failed_required or [], "missing_terms": missing_terms or []}


def _certificate_item(student, stage):
    # 只有還在辨識或等學生確認的檔案算「尚未確認」；辨識失敗（analysis_failed）的檔案不擋判斷
    unconfirmed = (SourceDocument.query
                   .filter(SourceDocument.owner_id == student.id, SourceDocument.document_type == "credential",
                           SourceDocument.status.in_(PENDING_DOCUMENT_STATUSES)).first())
    if unconfirmed is not None:
        return _item("insufficient_data", unit="張", basis=CERTIFICATE_BASIS,
                     detail="有證照文件尚未確認，確認後才能判斷。")
    status = certificate_status(student)
    if status["missing"] == 0:
        return _item("met", unit="張", basis=status["basis"],
                     detail=f"已採計 {status['counted_count']} 張。")
    result = "gap" if stage["formal"] else "progress"
    return _item(result, status["missing"], "張", f"已採計 {status['counted_count']} 張，還差 {status['missing']} 張。",
                 status["basis"])


def _missing_terms(student, admission_year, ended_terms):
    """已結束、但沒有已確認課程紀錄的學期；school_year 可能存民國學年度，也可能存年級。"""
    courses = (LearningCourseRecord.query
               .filter_by(student_id=student.id, confirmation_status="confirmed").all())
    have = {(course.school_year, normalize_semester(course.semester)) for course in courses}
    return [(year, semester) for year, semester in ended_terms
            if (year, semester) not in have and (year - admission_year + 1, semester) not in have]


def _failed_required(student, table):
    """必修類別、已確認不及格，而且沒有同課名已確認及格的課程名稱。"""
    courses, _ = _confirmed_courses(student)
    passed = {normalize_course_name(c.course_name) for c in courses if c.acquisition_status == "passed"}
    failed = []
    for course in courses:
        key = normalize_course_name(course.course_name)
        entry = table.get(key)
        if (course.acquisition_status == "not_passed" and entry and entry["category"] in REQUIRED_CATEGORIES
                and key not in passed and course.course_name not in failed):
            failed.append(course.course_name)
    return failed


def _credit_items(student, stage, curriculum):
    profile = student.student_profile
    year = profile.admission_year if profile else None
    credits = credit_status(student, curriculum=curriculum)
    if credits["earned"] is None:
        return {name: _item("rule_unverified", detail=credits["reason"]) for name in _CREDIT_ITEM_KEYS}
    basis = credits["source"]
    missing = _missing_terms(student, year, stage["ended_terms"])
    if missing:
        text = "、".join(f"{y}{s}" for y, s in missing)
        return {name: _item("insufficient_data", basis=basis, missing_terms=missing,
                            detail=f"這些學期還沒有已確認的成績單：{text}。")
                for name in _CREDIT_ITEM_KEYS}
    if credits["unmatched"]:
        # 對不到科目表的課沒有算進學分，硬判會變成假缺口：三項都改為待人工確認
        detail = unmatched_detail(credits)
        return {name: dict(_item("rule_unverified", basis=basis, detail=detail), unknown_courses=credits["unknown"])
                for name in _CREDIT_ITEM_KEYS}
    pending = TransferCreditRecord.query.filter(TransferCreditRecord.student_id == student.id,
                                                TransferCreditRecord.status != "completed").first()
    capacity = stage["remaining_terms"] * MAX_CREDITS_PER_TERM_SENIOR
    failed = _failed_required(student, curriculum[year]) if stage["formal"] else []
    items = {}
    for name, key in _CREDIT_ITEM_KEYS.items():
        short = credits["gaps"][key]
        detail = f"已修 {credits['earned'][key]} 學分，規定 {credits['needed'][key]} 學分。"
        if pending is not None:
            items[name] = _item("transfer_pending", short, detail=detail + "抵免尚未完成。", basis=basis)
        elif short == 0:
            items[name] = _item("met", detail=detail, basis=basis)
        elif not stage["formal"]:
            items[name] = _item("progress", short, detail=detail, basis=basis)
        elif (name == "required_credits" and failed) or short > capacity:
            items[name] = _item("gap", short, detail=detail, basis=basis,
                                failed_required=failed if name == "required_credits" else [])
        else:
            items[name] = _item("progress", short, detail=detail, basis=basis)
    return items


OVERALL_LABELS = {
    "gap": ("有項目出現缺口", "tag--danger"),
    "waiting": ("有項目資料不足或待確認", "tag--warn"),
    "met": ("各項目都已達成", "tag--ok"),
    "progress": ("修課中", "tag--warn"),
}


# 功能 C-11、F-17、F-19、F-20、F-23、F-24、F-25、F-28、S-22、T-02、T-03、T-04｜共用程式
# 功能 T-05、T-06、T-07、T-09、T-12、T-23｜共用程式
def overall_result(assessment):
    """學生頁頂端的整體狀態，跟各項目判斷結果一致：gap / waiting / met / progress。"""
    results = [data["result"] for data in assessment["items"].values()]
    if "gap" in results:
        return "gap"
    if any(result in ("insufficient_data", "transfer_pending", "rule_unverified") for result in results):
        return "waiting"
    if results and all(result == "met" for result in results):
        return "met"
    return "progress"


# 全系統唯一一份「畢業缺口」判定與用語（2026-11-25）：導師首頁、名單、預警、Excel、科主任各頁都從這裡拿，
# 不要在別處再用 assess 結果自己分類或自己寫字樣。
STATUS_LABELS = {
    "met": ("已達門檻", "tag--ok"),
    "gap": ("有缺口", "tag--danger"),
    "waiting": ("資料待確認", "tag--warn"),
    "progress": ("修課中", "tag--info"),
}
GAP_ITEM_NAMES = {"certificates": "專業證照", "required_credits": "必修學分",
                   "elective_credits": "選修學分", "total_credits": "總學分"}


# 功能 C-11、F-17、F-19、F-20、F-23、F-24、F-25、F-28、T-02、T-03、T-04、T-05｜共用程式
# 功能 T-06、T-07、T-09、T-12、T-23｜共用程式
def gap_items(assessment):
    """有缺口的項目，每項附好讀的文字，例如「必修學分差 6 學分」。"""
    rows = []
    for key, data in (assessment.get("items") or {}).items():
        if data.get("result") != "gap":
            continue
        name = GAP_ITEM_NAMES.get(key, key)
        short, unit = data.get("current_amount"), data.get("unit") or "學分"
        text = f"{name}差 {short} {unit}" if short is not None else f"{name}有缺口"
        rows.append({"key": key, "name": name, "short": short, "unit": unit, "text": text})
    return rows


# 讀寫的資料表：證照成果、課程規劃版本、課程與成績紀錄、原始文件、系統設定、轉學生抵免進度紀錄
# 功能 C-11、F-17、F-19、F-20、F-23、F-24、F-25、F-28、T-02、T-03、T-04、T-05｜共用程式
# 功能 T-06、T-07、T-09、T-12、T-23｜共用程式
def student_status(student, today=None, curriculum=None, assessment=None):
    """一位學生的畢業缺口判定：key（met／gap／waiting／progress）、label、tag、gap_items、assessment。"""
    assessment = assessment if assessment is not None else assess(student, today=today, curriculum=curriculum)
    key = overall_result(assessment)
    label, tag = STATUS_LABELS[key]
    return {"key": key, "label": label, "tag": tag, "gap_items": gap_items(assessment), "assessment": assessment}


# 功能 C-11、T-02、T-03、T-04、T-05、T-06、T-07、T-09｜共用程式
def status_text(status):
    """一行文字：有缺口時附項目，其餘只有名稱。Excel 與名單用。"""
    if status["key"] == "gap" and status["gap_items"]:
        return f"{status['label']}（{'、'.join(row['text'] for row in status['gap_items'])}）"
    return status["label"]


# 彙整適用規則與學生階段，供門檻提醒使用。
# 讀寫的資料表：證照成果、課程規劃版本、課程與成績紀錄、原始文件、系統設定、轉學生抵免進度紀錄
# 功能 C-11、C-15、F-17、F-19、F-20、F-23、F-24、F-25、F-28、S-22、T-02、T-03｜共用程式
# 功能 T-04、T-05、T-06、T-07、T-09、T-10、T-12、T-23｜共用程式
def assess(student, today=None, curriculum=None):
    """四個項目的判斷結果。load_curriculum() 只讀一次；既有 evaluate 不受影響。"""
    today = check_today() if today is None else today
    curriculum = load_curriculum() if curriculum is None else curriculum
    profile = student.student_profile
    stage = student_stage(profile.admission_year if profile else None, today)
    items = {"certificates": _certificate_item(student, stage)}
    items.update(_credit_items(student, stage, curriculum))
    return {"stage": stage, "items": items}


# ---- 照修業科目表看進度（2026-12-28 使用者：科目表有寫每個年級該修完多少，照那個看有沒有落後）----
# 只「多說一句話」：不改上面 met／gap／waiting／progress 的判定，也不掛進 assess()，所以其他頁面完全不受影響。
SCHEDULE_NO_DATA = "科目表還沒有各學期的資料，暫時無法判斷進度。"


def _schedule(status, text, **numbers):
    return {"status": status, "text": text, "admission_year": None, "through": None,
            "expected": None, "earned": None, "behind": None, **numbers}


def _scheduled_required(year):
    """管理員確認過的那一版修業科目表裡，必修類別各學期學分的合計（長度 10）；
    沒有確認版、或有任何一門必修沒有各學期學分，回傳 None。"""
    from app.services.curriculum_agent_service import published_versions
    version = published_versions().get(year)
    required = [course for course in version.courses if course.category in REQUIRED_CATEGORIES] if version else []
    totals = [0] * TOTAL_TERMS
    for course in required:
        terms = course.term_credits_json
        if not isinstance(terms, list) or len(terms) != TOTAL_TERMS or not all(isinstance(n, int) for n in terms):
            return None
        totals = [total + n for total, n in zip(totals, terms)]
    return totals if required else None


# 讀寫的資料表：課程規劃版本、課程與成績紀錄、系統設定、轉學生抵免進度紀錄
# 功能 S-22｜共用程式
def schedule_progress(student, today=None, curriculum=None):
    """照修業科目表，到「已經結束的學期」為止必修該修完幾學分，學生已確認及格的必修有沒有跟上。
    回傳 {status, text, admission_year, through, expected, earned, behind}：
    status 是 on_track（跟得上）、behind（落後）、unknown（無法判斷，text 會說原因）；text 是直接給學生看的一句話。
    只用已確認、及格的成績；資料不夠就說無法判斷，不猜。"""
    today = check_today() if today is None else today
    profile = student.student_profile
    year = profile.admission_year if profile else None
    stage = student_stage(year, today)
    if stage["grade"] is None:
        return _schedule("unknown", "還沒有入學年度的資料，暫時無法判斷進度。")
    schedule = _scheduled_required(year)
    if schedule is None:
        return _schedule("unknown", SCHEDULE_NO_DATA, admission_year=year)
    ended = min(len(stage["ended_terms"]), TOTAL_TERMS)
    if ended == 0:
        return _schedule("on_track", "你現在讀專一上，還沒有已經結束的學期，下學期開始才會比對進度。",
                         admission_year=year, expected=0)
    through = TERM_LABELS[ended - 1]
    expected = sum(schedule[:ended])
    known = {"admission_year": year, "through": through, "expected": expected}
    credits = credit_status(student, curriculum=curriculum)
    if credits["earned"] is None:
        return _schedule("unknown", f"{credits['reason']}暫時無法判斷進度。", **known)
    if not _confirmed_courses(student)[0]:
        return _schedule("unknown", "還沒有已確認的成績單，暫時無法判斷進度。", **known)
    missing = _missing_terms(student, year, stage["ended_terms"][:TOTAL_TERMS])
    if missing:
        text = "、".join(f"{y}{s}" for y, s in missing)
        return _schedule("unknown", f"這些學期還沒有已確認的成績單：{text}，暫時無法判斷進度。", **known)
    if credits["unmatched"]:
        return _schedule("unknown", f"有 {len(credits['unmatched'])} 門課對不到科目表，學分還沒算進去，暫時無法判斷進度。", **known)
    if TransferCreditRecord.query.filter(TransferCreditRecord.student_id == student.id,
                                         TransferCreditRecord.status != "completed").first() is not None:
        return _schedule("unknown", "抵免還沒完成，暫時無法判斷進度。", **known)
    earned = credits["earned"]["required"]
    behind = max(expected - earned, 0)
    lead = f"照 {year} 學年度入學的修業科目表，到{through}結束應修完必修 {expected} 學分，你已通過 {earned} 學分，"
    return _schedule("behind" if behind else "on_track", lead + (f"落後 {behind} 學分。" if behind else "進度跟得上。"),
                     earned=earned, behind=behind, **known)


# ---- 補救方式文字（只引用實施要點，不替學科辦決定）----
CERTIFICATE_REMEDY = (
    f"依{CERTIFICATE_BASIS}，適用 109 學年度（含）以後入學的日間部五年制學生。"
    "未能通過證照門檻者，可擇一補救："
    "（1）修畢額外加選六學分專業選修；"
    "（2）修畢且取得微學分學程或學分學程並加選三學分專業選修；"
    "（3）採計輔導課程及服務時數：缺三張須報考任三張證照、完成 12 小時輔導課程與 24 小時資訊技術實作，"
    "缺二張須報考任二張並完成 24 小時資訊技術實作，缺一張須報考任一張並完成 12 小時資訊技術實作"
    "（除打字證照外，各類證照須報考並到考但未通過者適用，需檢附未通過紀錄文件）；"
    "（4）獲得校內外資訊相關競賽前三名；"
    "（5）取得國立大專院校入學資格；"
    "（6）其他特殊狀況，經科務會議同意者。")
CREDIT_REMEDY = "請洽科辦確認補修方式。"
REMEDY_TEXT = {
    "certificates": CERTIFICATE_REMEDY,
    "required_credits": CREDIT_REMEDY,
    "elective_credits": CREDIT_REMEDY,
    "total_credits": CREDIT_REMEDY,
}
RESULT_LABELS = {
    "met": ("已達成", "tag--ok"), "gap": ("有缺口", "tag--danger"),
    "insufficient_data": ("資料不足", "tag--warn"), "transfer_pending": ("抵免待核對", "tag--warn"),
    "rule_unverified": ("待人工確認", "tag--warn"), "progress": ("修課中", "tag--warn"),
}
DISCLAIMER = "僅供提醒，本系統只幫你先對照。正式畢業資格審查由教務處負責（專四下、專五上教務處會請學生填寫自評表），以學校審核結果為準。"
