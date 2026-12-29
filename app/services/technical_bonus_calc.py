"""技優甄審優待加分：照簡章固定規則算每張證照、每項競賽對一個校系可加幾 %（12-02 使用者要求）。

原則（使用者定的）：資料從簡章抓、人可以核對；分數由系統照固定規則算，**不用 AI 判斷**；每個數字都附簡章頁碼。

資料
- 加分標準表：app/content/technical_bonus_116.json（印的第 11～12 頁，見 services/technical_bonus.py）。
- 附錄二對照表：資料表 admission_skill_relevance（種子 app/content/technical_bonus_relevance_116.json，
  印的第 27～37 頁，scripts/build_technical_bonus_relevance.py 抽出、逐格核對過）。資料表還沒匯入時改讀種子檔。

規則
- 只算技優甄審管道的校系（志願代碼是數字，且招生類別在附錄二找得到）；其他管道回「這個管道沒有優待加分」。
- 只看學生已確認的證照（confirmation_status=confirmed）與已確認的競賽經歷。
- 甲級技術士證：職類列在該類別（不分相關度）→ 25%；乙級：依該類別的高、中、低相關 → 15%、8%、4%；
  只列「(甲級)」的職類，乙級不算。專技普考：高、中相關 → 15%、8%；專技高考：列在該類別 → 25%。
- 競賽：看得出是哪一種競賽、第幾名，而且職類或競賽名稱列在該類別，才照加分表給 %。
- 名稱只做明確的正規化（全形半形、空白、「技術士證」「乙級」這類字樣、原文的「A-B」「A(B)」寫法），
  比對不到就回「對不上，請自己對照第 N 頁」，不猜。
- 同時有多項時只取最高的一項（簡章第 12 頁備註 2：限選擇一項優待加分）。
- 不算加分後的總成績；一律附「以學校審查為準」。
"""

import json
import re
import unicodedata
from functools import lru_cache
from pathlib import Path

from app.services import technical_bonus, upkeep_files

REVIEW_NOTE = "以學校審查為準。"
ONLY_ONE_NOTE = "同時有多項時只能選一項加分，這裡只算最高的一項（簡章備註 2）。"
LEVELS = ("高度相關", "中度相關", "低度相關")
SHORT_LEVEL = {"高度相關": "高度相關", "中度相關": "中度相關", "低度相關": "低度相關"}


# ---------- 對照表資料 ----------

# 讀出技優加分計算用的基本資料
# 功能 C-06、S-55、S-56、S-57、S-72｜共用程式
def seed():
    """管理員上傳過新年度的檔就用那一份，沒有就用程式附的。"""
    return _parsed(upkeep_files.text("data", "bonus-relevance"))


@lru_cache(maxsize=2)
def _parsed(content):
    return json.loads(content)


# 讀寫的資料表：技優招生類別與職類相關程度對照
def import_seed(path=None):
    """把種子檔匯入 admission_skill_relevance（同一學年度先清掉再匯入，可重複執行）。回傳匯入列數。"""
    from app.extensions import db
    from app.models import AdmissionSkillRelevance

    data = json.loads(Path(path).read_text(encoding="utf-8")) if path else seed()
    year = data["source"]["school_year"]
    AdmissionSkillRelevance.query.filter_by(school_year=year).delete()
    for row in data["rows"]:
        db.session.add(AdmissionSkillRelevance(
            school_year=year, category_code=row["category_code"], category_name=row["category_name"],
            category_key=row["category_key"], qualification=row["qualification"], item_code=row["item_code"] or None,
            item_name=row["item_name"], relevance=row["relevance"], printed_page=row["printed_page"],
            pdf_page=row["pdf_page"], continued_pdf_page=row.get("continued_on_pdf_page")))
    db.session.commit()
    return len(data["rows"])


def _row_dict(row):
    return {"category_code": row.category_code, "category_name": row.category_name, "category_key": row.category_key,
            "qualification": row.qualification, "item_code": row.item_code or "", "item_name": row.item_name,
            "relevance": row.relevance, "printed_page": row.printed_page, "pdf_page": row.pdf_page}


# 讀寫的資料表：技優招生類別與職類相關程度對照
# 功能 C-06、S-55、S-56、S-57、S-72｜共用程式
def school_year():
    """加分資料是哪一個學年度的簡章。"""
    return seed()["source"]["school_year"]


# 讀寫的資料表：技優招生類別與職類相關程度對照
# 功能 C-06、S-55、S-56、S-57、S-72｜共用程式
def category_rows(category_key, year=None):
    """這個招生類別在附錄二的所有格。資料表有這一學年度的資料就用資料表，否則讀種子檔。"""
    from app.models import AdmissionSkillRelevance

    year = year or school_year()

    if upkeep_files.active("data", "bonus-relevance") and year == school_year():   # 管理員上傳過就以那一份為準
        return [row for row in seed()["rows"] if row["category_key"] == category_key]
    try:
        if AdmissionSkillRelevance.query.filter_by(school_year=year).first() is not None:
            return [_row_dict(row) for row in AdmissionSkillRelevance.query.filter_by(
                school_year=year, category_key=category_key).order_by(AdmissionSkillRelevance.id)]
    except Exception:  # 資料表還沒建（舊資料庫沒跑遷移）：改讀種子檔
        from app.extensions import db
        db.session.rollback()
    return [row for row in seed()["rows"] if row["category_key"] == category_key]


# 功能 C-06、S-55、S-56、S-57、S-72｜共用程式
def category_info(category_key):
    for category in seed()["categories"]:
        if category["key"] == category_key:
            return category
    return None


# 功能 C-06、S-55、S-56、S-57、S-72｜共用程式
def normalize_category(text):
    """「管理類（四）」「管理類(四)」「管理類 四」都當成「管理類四」。"""
    return re.sub(r"[\s（）()]", "", unicodedata.normalize("NFKC", text or ""))


def _pages_text(category):
    printed = category["printed_pages"]
    return f"第 {printed[0]} 頁" if len(printed) == 1 else f"第 {printed[0]}～{printed[-1]} 頁"


# 功能 C-06、S-55、S-56、S-57、S-72｜共用程式
def appendix_link(pdf_page):
    return f"{seed()['source']['pdf_url']}#page={pdf_page}"


# ---------- 名稱正規化 ----------

LEVEL_WORDS = ("甲級", "乙級", "丙級", "單一級")
STRIP_WORDS = ("技術士證", "技術士", "證照", "及格證書", "證書", "職類")


# 功能 C-06、S-55、S-56、S-57、S-72｜共用程式
def normalize_name(text):
    """明確的寫法統一：全形轉半形（NFKC）、去空白、去掉「技術士證」「乙級」「職類」等字樣與開頭的職類代碼。"""
    text = unicodedata.normalize("NFKC", text or "")
    text = re.sub(r"\s", "", text)
    text = re.sub(r"^\d{5}", "", text)
    for word in LEVEL_WORDS + STRIP_WORDS:
        text = text.replace(word, "")
    return text


# 功能 C-06、S-55、S-56、S-57、S-72｜共用程式
def name_variants(item_name):
    """簡章一格可以接受的寫法：原文、去掉括號的部分、括號裡的部分、「A-B」的 B、「A/B/C」的每一個。"""
    variants = set()
    for part in normalize_name(item_name).split("/"):
        if not part:
            continue
        variants.add(part)
        outside = re.sub(r"\([^)]*\)", "", part)
        if outside:
            variants.add(outside)
        variants.update(inner for inner in re.findall(r"\(([^)]*)\)", part) if inner)
        if "-" in part:
            variants.add(part.split("-", 1)[1])
    return variants


def _find(rows, qualification, name):
    """name（已正規化）完全等於某一格的寫法之一 → 回傳那些格。"""
    return [row for row in rows if row["qualification"] in qualification and name in name_variants(row["item_name"])]


def _contains(rows, qualification, text):
    """競賽：紀錄文字裡出現某一格的寫法（至少 2 個字）→ 回傳最長那個寫法對到的格。"""
    best, best_len = None, 0
    for row in rows:
        if row["qualification"] not in qualification:
            continue
        for variant in name_variants(row["item_name"]):
            if len(variant) >= 2 and variant in text and len(variant) > best_len:
                best, best_len = row, len(variant)
    return best


# ---------- 加分表 ----------

def _bonus_row(row_id):
    return next(row for row in technical_bonus.load()["rows"] if row["id"] == row_id)


def _bonus_ref(row):
    return {"id": row["id"], "printed_page": row["printed_page"], "pdf_page": row["pdf_page"],
            "url": technical_bonus.pdf_link(row["pdf_page"])}


def _level_percent(row_id, relevance):
    """乙級、普考的 % 照加分表原文：percents 依「高、中、低」排列。"""
    percents = _bonus_row(row_id)["percents"]
    index = LEVELS.index(relevance)
    return percents[index] if index < len(percents) else None


# ---------- 單項計算 ----------

def _item(kind, title, status, percent=None, reason="", appendix=None, bonus=None, relevance=None):
    return {"kind": kind, "title": title, "status": status, "percent": percent, "reason": reason,
            "relevance": relevance,
            "appendix": ({"printed_page": appendix["printed_page"], "pdf_page": appendix["pdf_page"],
                          "url": appendix_link(appendix["pdf_page"]), "item_name": appendix["item_name"],
                          "item_code": appendix["item_code"]} if appendix else None),
            "bonus": _bonus_ref(bonus) if bonus else None}


def _credential_level(record):
    text = unicodedata.normalize("NFKC", f"{record.credential_name or ''}{record.level or ''}")
    for word in ("甲級", "乙級", "丙級", "單一級"):
        if word in text:
            return word
    if "高等考試" in text or "專技高考" in text or "高考" in text:
        return "高考"
    if "普通考試" in text or "專技普考" in text or "普考" in text:
        return "普考"
    return None


def _strip_exam(text):
    for word in ("專門職業及技術人員", "高等考試", "普通考試", "專技", "高考", "普考"):
        text = text.replace(word, "")
    return text


# 功能 C-06、S-55、S-56、S-57、S-72｜共用程式
def credential_item(record, rows, category):
    title = record.credential_name
    level = _credential_level(record)
    pages = _pages_text(category)
    unmatched = f"對不上：職類名稱在附錄二「{category['name']}」找不到一樣的寫法，請自己對照附錄二{pages}。"
    if level in ("丙級", None):
        reason = ("加分表只列甲級、乙級技術士證，沒有丙級。" if level == "丙級"
                  else "看不出是甲級、乙級還是專技考試，系統不算；請自己對照加分表。")
        return _item("證照", title, "not_in_table", reason=reason)
    if level == "單一級":
        return _item("證照", title, "unmatched", reason=f"單一級技術士證要自己對照簡章第 9 頁備註 3 與附錄二{pages}。")
    name = normalize_name(record.credential_name)
    if level == "甲級":
        found = _find(rows, ("certificate",), name)
        if not found:
            return _item("證照", title, "unmatched", reason=unmatched)
        bonus = _bonus_row("cert-a")
        return _item("證照", title, "ok", bonus["percents"][0], bonus=bonus, appendix=found[0], relevance="甲級（不分相關度）",
                     reason=f"甲級技術士證，職類「{found[0]['item_name']}」列在{category['name']}，甲級不分相關度")
    if level == "乙級":
        found = _find(rows, ("certificate",), name)
        graded = [row for row in found if row["relevance"] in LEVELS]
        if not graded:
            if found:
                return _item("證照", title, "zero", 0, appendix=found[0], relevance=found[0]["relevance"],
                             reason=f"這個職類在{category['name']}只採甲級（附錄二第 {found[0]['printed_page']} 頁寫「{found[0]['item_name']}」），乙級不加分")
            return _item("證照", title, "unmatched", reason=unmatched)
        row = min(graded, key=lambda r: LEVELS.index(r["relevance"]))
        bonus = _bonus_row("cert-b")
        return _item("證照", title, "ok", _level_percent("cert-b", row["relevance"]), bonus=bonus, appendix=row,
                     relevance=row["relevance"],
                     reason=f"乙級技術士證，{category['key']}{row['relevance']}")
    exam_name = _strip_exam(name)
    if level == "普考":
        found = [row for row in _find(rows, ("exam_general",), exam_name) if row["relevance"] in LEVELS]
        if not found:
            return _item("證照", title, "unmatched", reason=unmatched)
        row = min(found, key=lambda r: LEVELS.index(r["relevance"]))
        bonus = _bonus_row("exam-general")
        return _item("證照", title, "ok", _level_percent("exam-general", row["relevance"]), bonus=bonus, appendix=row,
                     relevance=row["relevance"], reason=f"專技普考，{category['key']}{row['relevance']}")
    found = _find(rows, ("exam_senior",), exam_name)
    if not found:
        return _item("證照", title, "unmatched", reason=unmatched)
    bonus = _bonus_row("exam-senior")
    return _item("證照", title, "ok", bonus["percents"][0], bonus=bonus, appendix=found[0], relevance="未分相關度",
                 reason=f"專技高考，類科「{found[0]['item_name']}」列在{category['name']}")


CHINESE_DIGITS = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5}
MEDALS = {"金牌": 1, "銀牌": 2, "銅牌": 3}


# 功能 C-06、S-55、S-56、S-57、S-72｜共用程式
def parse_rank(text):
    """「第3名」「第三名」「金牌」→ 3／1；「佳作」→ "佳作"；「優勝」→ "優勝"；看不出來 → None。"""
    match = re.search(r"第\s*([0-9]+|[一二三四五])\s*名", text)
    if match:
        value = match.group(1)
        return int(value) if value.isdigit() else CHINESE_DIGITS[value]
    for word, rank in MEDALS.items():
        if word in text:
            return rank
    for word in ("佳作", "優勝"):
        if word in text:
            return word
    return None


def _rank_row(group, rank):
    """競賽組別＋名次 → 加分表的列 id；對不到回 None。"""
    if group == "national-youth":
        return {1: "national-youth-1", 2: "national-youth-2", 3: "national-youth-3", 4: "national-youth-4", 5: "national-youth-4"}.get(rank)
    if group == "national-junior":
        return {1: "national-junior-top3", 2: "national-junior-top3", 3: "national-junior-top3",
                4: "national-junior-4", 5: "national-junior-4"}.get(rank)
    if group == "science":
        return {1: "science-1", 2: "science-2", 3: "science-2", 4: "science-4", "佳作": "science-4"}.get(rank)
    if group == "intl":
        return "intl-top3" if rank in (1, 2, 3) else ("intl-merit" if rank == "優勝" else None)
    if group == "asia":
        return "asia-top3" if rank in (1, 2, 3) else ("asia-merit" if rank == "優勝" else None)
    if group == "gov":
        if rank in (1, 2, 3):
            return "gov-top3"
        return "gov-other" if rank is not None else None
    return None


# 競賽組別 → 附錄二哪一欄
GROUP_COLUMNS = {"intl": ("intl_competition", "intl_subject"), "asia": ("intl_competition",),
                 "national-youth": ("national_competition",), "national-junior": ("national_competition",),
                 "science": ("exhibition",), "gov": ("exhibition",)}


# 功能 C-06、S-55、S-56、S-57、S-72｜共用程式
def competition_item(portfolio, rows, category):
    title = portfolio.title
    text = normalize_name(f"{portfolio.title or ''}{portfolio.achievement or ''}")
    pages = _pages_text(category)
    group, label = technical_bonus._competition_match(f"{portfolio.title} {portfolio.achievement or ''}")
    if group not in GROUP_COLUMNS:
        return _item("競賽", title, "unmatched" if group or label else "not_in_table",
                     reason=(f"對不上：看不出是加分表的哪一種競賽，請自己對照加分標準表與附錄二{pages}。"
                             if group or label else "加分表裡沒有對應的競賽（校內或非政府主辦的競賽通常不在表內）。"))
    if group == "national-youth" and not any(word in text for word in ("青年", "身心障礙")):
        return _item("競賽", title, "unmatched",
                     reason="對不上：沒寫是青年組還是青少年組（加分不同），請自己對照加分標準表。")
    rank = parse_rank(text)
    row_id = _rank_row(group, rank)
    if row_id is None:
        return _item("競賽", title, "unmatched", reason="對不上：看不出名次（或這個名次不在加分表），請自己對照加分標準表。")
    appendix = _contains(rows, GROUP_COLUMNS[group], text)
    if appendix is None:
        return _item("競賽", title, "unmatched",
                     reason=f"對不上：職類或競賽名稱在附錄二「{category['name']}」找不到，請自己對照附錄二{pages}。")
    bonus = _bonus_row(row_id)
    if len(bonus["percents"]) != 1:
        return _item("競賽", title, "unmatched", reason=f"加分表寫「{bonus['bonus_text']}」，要由委員會認定，請自己對照第 {bonus['printed_page']} 頁。")
    return _item("競賽", title, "ok", bonus["percents"][0], bonus=bonus, appendix=appendix, relevance="未分相關度",
                 reason=f"{'、'.join(bonus['names'])}{bonus['rank']}，「{appendix['item_name']}」列在{category['name']}")


# ---------- 對一個校系 ----------

# 功能 C-06、S-55、S-56、S-57、S-72｜共用程式
def is_skill_review(program):
    from app.services.admission_schedule import program_channel
    return program_channel(program) == "skill_review"


# 讀寫的資料表：技優招生類別與職類相關程度對照、證照成果、學習歷程成果
# 功能 C-06、S-55、S-56、S-57、S-72｜共用程式
def calculate(user, program):
    """回傳 {"applicable", "message", "percent", "best", "items", "category", "multiple", "summary", "review_note"}。"""
    from app.models import CredentialRecord, Portfolio

    result = {"applicable": False, "message": "", "percent": None, "best": None, "items": [], "category": None,
              "multiple": False, "summary": "", "review_note": REVIEW_NOTE, "year_note": ""}
    if not is_skill_review(program):
        result["message"] = "這個管道沒有優待加分（優待加分只用在二技技優甄審）。"
        return result
    category = category_info(normalize_category(program.admission_category))
    if category is None:
        result["message"] = (f"招生類別「{program.admission_category or '未填'}」在附錄二找不到，"
                             f"請自己對照簡章第 {'～'.join(map(str, seed()['source']['printed_pages']))} 頁。")
        return result
    result.update(applicable=True, category=category)
    if program.admission_year and program.admission_year != school_year():
        result["year_note"] = f"這個校系是 {program.admission_year} 學年度的資料，加分照 {school_year()} 學年度簡章算。"
    rows = category_rows(category["key"])
    credentials = (CredentialRecord.query.filter_by(student_id=user.id, confirmation_status="confirmed")
                   .order_by(CredentialRecord.id).all())
    competitions = (Portfolio.active().filter_by(student_id=user.id, category="competition", status="confirmed")
                    .order_by(Portfolio.id).all())
    items = [credential_item(record, rows, category) for record in credentials]
    items += [competition_item(item, rows, category) for item in competitions]
    result["items"] = items
    scored = [item for item in items if item["status"] == "ok"]
    if scored:
        best = max(scored, key=lambda item: item["percent"])
        result.update(best=best, percent=best["percent"], multiple=len(scored) > 1, summary=summary_text(best))
    return result


# 功能 C-06、S-55、S-56、S-57、S-72｜共用程式
def summary_text(item):
    """「＋15%（電腦軟體應用乙級，管理類四高度相關，附錄二第 34 頁；加分表第 12 頁）」"""
    return (f"＋{item['percent']}%（{item['title']}，{item['reason'].split('，', 1)[-1]}，"
            f"附錄二第 {item['appendix']['printed_page']} 頁；加分表第 {item['bonus']['printed_page']} 頁）")


# 讀寫的資料表：招生規則版本、學生升學目標
# 功能 C-06、S-72｜共用程式
def preference_programs(user):
    """學生的志願序（照順序）。"""
    from app.services import target_preferences
    return [target.program for target in target_preferences.current(user) if target.program]


# 讀寫的資料表：招生規則版本、技優招生類別與職類相關程度對照、證照成果、學習歷程成果、學生升學目標
# 功能 S-72｜共用程式
def plans_for(user):
    """優待加分頁「對照我的資料」：志願序每一所的計算結果 [(校系, 結果)]。"""
    return [(program, calculate(user, program)) for program in preference_programs(user)]


# 讀寫的資料表：技優招生類別與職類相關程度對照、證照成果、學習歷程成果
# 功能 S-55、S-56｜共用程式
def badge_for(user, program):
    """志願序頁的小標籤：有可加的 % 才回傳數字，其他回 None。"""
    try:
        result = calculate(user, program)
    except Exception:  # 算不出來就不顯示標籤，不影響頁面
        return None
    return result["percent"] if result["percent"] else None


# ---------- 小助手 ----------

ASK_WORDS = ("加分", "加幾", "加多少", "優待")


def _school_programs(user, text):
    """問句提到的學校（全名、核心名、常見簡稱，沿用小助手的 SCHOOL_ALIASES）→ (提到的志願, 志願序)。
    提到的學校不在志願序裡時，找那間學校技優甄審最接近資管的科系。"""
    from app.services.admission_service import published_programs
    from app.services.assistant_service import SCHOOL_ALIASES, _closest_info_programs, _school_core

    text = text.replace("台", "臺")
    ordered = preference_programs(user)
    schools = set()
    for program in ordered + published_programs():
        core = _school_core(program.school_name)
        if program.school_name.replace("台", "臺") in text or (len(core) >= 4 and core in text):
            schools.add(program.school_name)
    schools |= {school for alias, school in SCHOOL_ALIASES.items() if alias in text}
    if not schools:
        return [], ordered
    named = [program for program in ordered if program.school_name in schools]
    for school in sorted(schools - {program.school_name for program in named}):
        candidates = [p for p in published_programs() if p.school_name == school and is_skill_review(p)]
        named += (_closest_info_programs(candidates) or candidates)[:1]
    return named, ([] if not named else ordered)


def _only_level(result, level):
    items = [item for item in result["items"] if item["kind"] == "證照" and level in item["title"]]
    scored = [item for item in items if item["status"] == "ok"]
    best = max(scored, key=lambda item: item["percent"]) if scored else None
    return dict(result, items=items, best=best, percent=best["percent"] if best else None,
                multiple=len(scored) > 1, summary=summary_text(best) if best else "")


# 讀寫的資料表：招生規則版本、技優招生類別與職類相關程度對照、證照成果、學習歷程成果、學生升學目標
# 功能 C-06｜共用程式
def answer(user, message):
    """學生問「我的乙級對北商加幾分」「我有哪些優待加分」：用計算服務回答。回傳 (回答, 來源, 步驟, 連結) 或 None。"""
    if user is None or getattr(user, "role", None) != "student":
        return None
    text = re.sub(r"\s", "", message or "")
    if not any(word in text for word in ASK_WORDS) or "我" not in text:
        return None
    named, programs = _school_programs(user, text)
    picked = named or programs
    if not picked:
        return ("你的志願序還沒有校系，系統算不出優待加分。先到「目標校系」加入志願，或直接說學校名稱"
                f"（例如「我的乙級對北商加幾分」）。{REVIEW_NOTE}",
                [{"title": "證照競賽加分", "url": technical_bonus.PAGE_URL}], ["照簡章算優待加分"],
                [{"label": "看證照競賽加分表", "url": technical_bonus.PAGE_URL}])
    lines = []
    sources = []
    asked_level = next((word for word in ("甲級", "乙級") if word in text), None)
    for program in picked[:5]:
        result = calculate(user, program)
        if asked_level and result["applicable"]:
            # 問「我的乙級…」：只看那一級的證照（其他項目照樣列在加分頁）
            result = _only_level(result, asked_level)
        head = f"・{program.school_name} {program.department_name}（{program.admission_category or '類別未填'}）："
        if not result["applicable"]:
            lines.append(head + result["message"])
            continue
        if result["percent"]:
            lines.append(head + "可能的優待加分 " + result["summary"])
            best = result["best"]
            for ref in (best["appendix"], best["bonus"]):
                source = {"title": f"{school_year()} 學年度技優簡章第 {ref['printed_page']} 頁", "url": ref["url"]}
                if source not in sources:
                    sources.append(source)
        else:
            others = [item for item in result["items"] if item["status"] == "unmatched"]
            lines.append(head + ("目前算不出可加分的項目。" + (f"其中「{others[0]['title']}」{others[0]['reason']}" if others else "")))
        if result["multiple"]:
            lines.append("  " + ONLY_ONE_NOTE)
        if result["year_note"]:
            lines.append("  " + result["year_note"])
    body = "\n".join(lines)
    answer_text = (f"依 {school_year()} 學年度二技技優簡章的優待加分標準表（第 {technical_bonus.table_pages()} 頁）"
                   f"和附錄二對照表（第 {technical_bonus.relevance_pages()} 頁），"
                   f"系統照固定規則算出：\n{body}\n只算你已確認的證照和競賽；這是加在技優甄審的甄審實得總分，"
                   f"系統不換算加分後的總成績。{REVIEW_NOTE}\n逐項理由：{technical_bonus.PAGE_URL}")
    if not sources:
        sources = [{"title": f"{school_year()} 學年度技優簡章附錄二", "url": appendix_link(seed()["source"]["pdf_pages"][0])}]
    links = [{"label": "看我的優待加分", "url": technical_bonus.PAGE_URL}]
    return answer_text, sources[:4], ["照簡章算優待加分"], links
