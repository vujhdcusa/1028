"""缺件比對：用目標校系的備審加權，對照學生的學習資料與備審文件。

規則（寫在這裡，方便報告時說明；10-30 改版，原本只看「有沒有」，一筆證照就整類滿分）：
- 每個簡章項目對應到幾個資料類別，每個類別給一個 0～1 的完成度：
  - 成績：已確認科目平均 85 分以上＝1、75 以上＝0.75、60 以上＝0.5、未滿 60＝0.25；有科目但沒分數＝0.5。
  - 證照、競賽、活動、服務、幹部：1 筆＝0.5、2 筆以上＝1。
    外語類項目只採計語言檢定（規則在 app/content/readiness_rules.csv）。
  - 自傳與讀書計畫：有草稿＝0.5、學生自己改過（第 2 版以上）＝1。
  - 專題作品：作品類別或舊資料標題含「專題」「作品」的已確認經歷，1 件以上＝1
    （2026-11-17 使用者決定：專題通常只有一件，有一件就算完成）。
- 項目完成比例 = 各類完成度的平均。
- 整體準備度（12-02 使用者決定：拿掉基本分，從 0% 開始；11-29 曾加「基本分 20」，但 20 是系統自訂、沒有官方依據）：
    準備度 = Σ（項目可得分 × 完成比例）
    項目可得分 = 100 × 項目加權 ÷ Σ（全部項目加權）。
  配分比例完全照簡章各評分項目；什麼都沒準備是 0，準備一項加一項，全部備齊才是 100。
  「每一項怎樣算完成」（上面的完成度門檻）是本系統的標準，不是簡章規定。還沒對應到資料類別的簡章項目也佔配分（系統看不到，記 0 分，要自己準備）。
  文件項目也列入，所以文件沒寫不會顯示 100%。這是「依簡章配分的準備程度」，不是錄取機率。
- 每個項目的「補滿可加」= 項目可得分 ×（1 − 完成比例），給學校引導頁排先後。
"""

import csv
import re
from functools import lru_cache
from pathlib import Path

from app.models import CredentialRecord, LearningCourseRecord, Portfolio
from app.services import package_exclusion
from app.services.journey_service import CATEGORY_KEYS, CATEGORY_LABELS, EXPERIENCE_CATEGORIES, LEARNING_OUTCOME_CATEGORIES, build_journey

RULES_FILE = Path(__file__).resolve().parent.parent / "content" / "readiness_rules.csv"
PROJECT_PATTERN = package_exclusion.PROJECT_PATTERN

# 準備度的基本分：12-02 使用者決定拿掉（改成 0），配分完全照簡章，最沒有爭議。
# 11-29 曾設 20 分起點，但 20 是系統自訂、沒有官方依據。保留這個名稱給舊程式引用；改這個數字時畫面說明會跟著變。
READINESS_BASE = 0

DOCUMENT_LABELS = {"autobiography": "自傳與讀書計畫", "project": "專題作品"}
ALL_LABELS = {**CATEGORY_LABELS, **DOCUMENT_LABELS}

# 備審資料目錄（依「116 二技技優甄審」簡報的建議目錄）
CHAPTERS = [
    ("01", "封面與目錄", []),
    ("02", "報名資格證明", []),
    ("03", "歷年成績單與排名", ["grades"]),
    ("04", "自傳", ["autobiography"]),
    ("05", "讀書計畫", ["autobiography"]),
    ("06", "證照證明", ["credential"]),
    ("07", "競賽成果", ["competition"]),
    ("08", "專題／作品集", ["project", "internship"]),  # 照簡章排時，實習會自己一章（prospectus_toc）
    ("09", "社團與幹部經歷", ["activity", "leadership"]),
    ("10", "其他有利審查資料", ["service"]),
]


@lru_cache(maxsize=1)
def _credential_rules():
    """（項目名稱規則, 認可證照規則）清單；讀 CSV，方便老師或組員直接改。"""
    with RULES_FILE.open(encoding="utf-8-sig") as handle:
        return [(re.compile(row["項目關鍵字"]), re.compile(row["認可證照關鍵字"], re.IGNORECASE))
                for row in csv.DictReader(handle)]


def _count_level(count):
    return 0.0 if count == 0 else (0.5 if count == 1 else 1.0)


# 11-29 使用者：「準備度排行怎麼全是 100？」專三只有 4 門課、平均 86 就算成績單滿分。
# 改成「平均分數 × 修課涵蓋率」：已修完的學期數 × 每學期至少 8 門（資管科每學期約 10～14 門，抓保守值）。
COURSES_PER_SEMESTER = 8


def _grade_level(scores, course_count, expected_courses=0):
    if not course_count:
        return 0.0
    if not scores:
        base = 0.5
    else:
        average = sum(scores) / len(scores)
        base = 1.0 if average >= 85 else 0.75 if average >= 75 else 0.5 if average >= 60 else 0.25
    coverage = 1.0 if not expected_courses else min(1.0, course_count / expected_courses)
    return base * coverage


def _expected_courses(student):
    """已修完的學期該有幾門課；專一或不知道年級時回傳 0（不扣涵蓋率）。"""
    from app.services.student_rules import grade_of  # 避免互相引用
    grade = grade_of(student) if student is not None else None
    return 0 if not grade else (grade - 1) * 2 * COURSES_PER_SEMESTER


# 讀寫的資料表：證照成果、課程與成績紀錄、學習歷程成果
# 很多功能都會用到（共 32 個功能），改這裡會影響全站，改之前先跑完整測試
def student_evidence(student, journey=None):
    """學生的資料一次查好；排行一次比對幾十間校系時重複使用，不要每間都查一次資料庫。"""
    # 畫面上的五年資料夾也顯示草稿，不能直接把它的 totals 用於評估。
    courses = LearningCourseRecord.query.filter_by(student_id=student.id, confirmation_status="confirmed").all()
    credentials = CredentialRecord.query.filter_by(student_id=student.id, confirmation_status="confirmed").all()
    records = (Portfolio.active().filter_by(student_id=student.id)
               .filter_by(status="confirmed").all())
    # 預設只算學生願意放進備審的資料；"full" 是全部已確認資料，給簡章規定必備的類別用。
    kept = _summarize([c for c in courses if not c.excluded_from_package],
                      [c for c in credentials if not c.excluded_from_package],
                      [r for r in records if not r.excluded_from_package])
    kept["full"] = _summarize(courses, credentials, records)
    kept["expected_courses"] = kept["full"]["expected_courses"] = _expected_courses(student)
    return kept


def _summarize(courses, credentials, records):
    totals = {key: 0 for key in CATEGORY_KEYS}
    totals["grades"] = len(courses)
    totals["credential"] = len(credentials)
    for record in records:
        # 獎狀算進競賽；實習與學習檔案算進專題作品（見 project_count），沒有自己的計數欄。
        key = "competition" if record.category == "award" else record.category
        if key in EXPERIENCE_CATEGORIES and key in totals:
            totals[key] += 1
    return {
        "totals": totals,
        "scores": [course.score for course in courses if course.score is not None],
        "course_count": len(courses),
        "credential_names": [credential.credential_name or "" for credential in credentials],
        "project_count": sum(1 for record in records if record.category in ("project", *LEARNING_OUTCOME_CATEGORIES)
                                or PROJECT_PATTERN.search(record.title or "")),
    }


def _for_key(evidence, key, required):
    """簡章規定必備的類別用全部已確認資料，其餘只用學生願意放進備審的。"""
    return evidence.get("full", evidence) if key in required else evidence


def _autobiography_level(student, program):
    from app.services.autobiography_service import latest_draft, version_of  # 互相引用，放函式裡
    draft = latest_draft(student, program)
    return 0.0 if not draft else (1.0 if version_of(draft) >= 2 else 0.5)


def _level_hint(key, level, item_name, evidence, required=()):
    """還沒滿分的類別差在哪（12-02 使用者：小助手寫「部分備齊」卻沒說還差什麼）。滿分或沒有資料回傳空字串。"""
    if level >= 1 or level == 0:
        return ""
    label = ALL_LABELS.get(key, key)
    evidence = _for_key(evidence, key, required)
    if key == "grades":
        hints, scores = [], evidence["scores"]
        expected, count = evidence.get("expected_courses", 0), evidence["course_count"]
        if expected and count < expected:
            hints.append(f"已確認 {count} 門課，以你的年級約要 {expected} 門，把其他學期的成績單傳上來確認")
        if not scores:
            hints.append("成績沒有分數")
        elif sum(scores) / len(scores) < 85:
            hints.append(f"平均 {sum(scores) / len(scores):.0f} 分，85 分以上才算滿")
        return "；".join(hints)
    if key == "autobiography":
        return "自傳只有第 1 版，改到第 2 版才算滿"
    if key == "credential":
        for item_rule, credential_rule in _credential_rules():
            if item_rule.search(item_name or ""):
                count = sum(1 for name in evidence["credential_names"] if credential_rule.search(name))
                return f"符合這一項的證照只有 {count} 張，2 張以上才算滿"
    return f"{label}只有 1 筆，2 筆以上才算滿"


def _key_level(key, item_name, evidence, student, program, required=()):
    evidence = _for_key(evidence, key, required)
    totals = evidence["totals"]
    if key == "grades":
        return _grade_level(evidence["scores"], evidence["course_count"], evidence.get("expected_courses", 0))
    if key == "credential":
        for item_rule, credential_rule in _credential_rules():
            if item_rule.search(item_name or ""):
                return _count_level(sum(1 for name in evidence["credential_names"] if credential_rule.search(name)))
        return _count_level(totals.get(key, 0))
    if key == "autobiography":
        return _autobiography_level(student, program)
    if key == "project":
        return 1.0 if evidence["project_count"] else 0.0
    return _count_level(totals.get(key, 0))


# 用學生資料比對招生規則，列出已具備及待補的項目。
# 讀寫的資料表：證照成果、課程與成績紀錄、學習歷程產出、學習歷程成果
# 很多功能都會用到（共 32 個功能），改這裡會影響全站，改之前先跑完整測試
def analyze_gap(student, program, journey=None, evidence=None):
    evidence = evidence or student_evidence(student, journey)
    required = package_exclusion.required_keys(program)
    items = []
    # 11-29 走查 R12：還沒對應到資料類別的項目也要算進分母，否則只對應到「成績 40%」的校系會顯示 100%。
    # 這些項目系統看不到，準備度記 0；unmapped_weight 讓畫面說明「有幾 % 要自己準備」。
    weighted, total_weight, mapped_weight, unmapped_weight = 0.0, 0, 0, 0
    for item in program.items:
        keys = item.category_keys
        record_keys = [key for key in keys if key in CATEGORY_KEYS]
        documents = [key for key in keys if key not in CATEGORY_KEYS]
        levels = {key: _key_level(key, item.source_item_name, evidence, student, program, required) for key in keys}
        have = [key for key in record_keys if levels[key] > 0]
        missing = [key for key in record_keys if levels[key] == 0]
        if not keys:
            fraction, status = None, "prepare"  # 簡章項目還沒對應到資料類別：系統看不到，記 0 分但配分仍算
            total_weight += item.weight_percent or 0
            unmapped_weight += item.weight_percent or 0
        else:
            fraction = sum(levels.values()) / len(keys)
            total_weight += item.weight_percent
            mapped_weight += item.weight_percent
            weighted += item.weight_percent * fraction
            if fraction == 1:
                status = "complete"
            elif not record_keys:
                status = "prepare"  # 只有自傳、專題等要自己準備的文件
            else:
                status = "partial" if fraction > 0 else "missing"
        items.append({
            "id": item.id,
            "name": item.source_item_name,
            "weight": item.weight_percent,
            "status": status,
            "fraction": fraction,
            "percent": None if fraction is None else round(fraction * 100),
            "have": have,
            "missing": missing,
            "documents": documents,
            "levels": levels,
            # 這個項目最該先補的類別：完成度最低的那一個（全滿時為 None）
            "next_key": min((key for key in keys if levels[key] < 1), key=lambda key: levels[key], default=None),
            "counts": {key: _for_key(evidence, key, required)["totals"].get(key, 0) for key in record_keys},
            "hints": [hint for key in keys if (hint := _level_hint(key, levels[key], item.source_item_name, evidence, required))],
            "mapping_pending": item.mapping_status != "confirmed",
            "requirement": item.requirement,
        })
    span = 100 - READINESS_BASE
    for entry in items:
        done = entry["fraction"] or 0  # 沒對應的項目記 0 分
        entry["max_points"] = round(span * (entry["weight"] or 0) / total_weight, 1) if total_weight else 0
        entry["points"] = round(span * (entry["weight"] or 0) * done / total_weight, 1) if total_weight else 0
        # 沒對應的項目系統補不了，不列進「最該先補」（和原本一樣 gain＝0）
        open_part = 0 if entry["fraction"] is None else 1 - entry["fraction"]
        entry["gain"] = round(span * (entry["weight"] or 0) * open_part / total_weight) if total_weight else 0
    # 全部項目都沒對應時仍是「算不出來」（None）
    readiness = round(READINESS_BASE + span * weighted / total_weight) if mapped_weight else None
    missing_keys = sorted({key for item in items for key in item["missing"]}, key=CATEGORY_KEYS.index)
    # 最該先補的項目：補滿可加最多的那一個
    open_items = [item for item in items if item["gain"] > 0]
    priority = max(open_items, key=lambda item: item["gain"], default=None)
    return {
        "program": program,
        "priority_id": priority["id"] if priority else None,
        "items": items,
        "readiness": readiness,
        "base": READINESS_BASE,
        "unmapped_weight": unmapped_weight,
        "missing_keys": missing_keys,
        "documents": sorted({key for item in items for key in item["documents"]}),
    }


# 12-02 使用者：檢查各校備審目錄。37 個校系的簡章有「其他佐審資料」「其他有利審查資料」這類評分項目，
# 但項目沒有分類，目錄的「10 其他有利審查資料」卻寫「此校系未列加權」，學生會以為不用準備。
# 項目沒有分類時，依名稱補上對應的章節（只影響目錄排序與說明，不改準備度的算法）。
_NAME_KEYS = (
    (("成績證明", "成績單"), ["grades"]),
    (("就學動機", "自傳", "讀書計畫"), ["autobiography"]),
    (("其他", "佐審", "有利", "書審", "選繳", "特殊表現", "優良事蹟"), ["service"]),
)


def _inferred_keys(name):
    name = name or ""
    for words, keys in _NAME_KEYS:
        if any(word in name for word in words):
            return keys
    return []


# 12-14 匯出比對（北商、臺中科大對簡章）：評分項目的分類只對到一部分，目錄就標錯。
# 簡章原文明寫的資料種類補進來（只影響目錄與章名的標示，不改準備度的算法）：
# 北商「其他 10%：競賽獎狀或競賽成果、其他有利審查文件」只對到競賽，「其他有利審查資料」那章就沒標配分；
# 臺中科大「其他有助於審查之資料（如競賽成果、社團參與等）」的括號寫在繳交資料那一行，競賽、社團被當成選放。
_TEXT_KEYS = (
    (("競賽",), ["competition"]),
    (("社團", "幹部"), ["activity", "leadership"]),
    (("其他有利", "其他有助", "有利審查", "有利於審查", "有助於審查", "佐審"), ["service"]),
)
# 章節 → 簡章「繳交資料」那一行出現哪些字，就算簡章有列這一章
_LISTED_WORDS = {"03": ("成績單",), "04": ("自傳",), "05": ("讀書計畫",), "06": ("證照",), "07": ("競賽",),
                 "08": ("專題", "作品"), "09": ("社團", "幹部"), "10": ("其他有利", "其他有助", "有利審查", "有助於審查")}


def _submit_text(program):
    """簡章「繳交資料：…」那一行（重點提醒的第一類）；沒有就回空字串。"""
    return "　".join(str(note.get("text") or "") for note in (getattr(program, "highlights", None) or [])
                    if isinstance(note, dict) and str(note.get("text") or "").startswith("繳交資料"))


def _text_keys(item, submit):
    """這個評分項目的名稱、要求說明，以及繳交資料裡緊跟在它名稱後面的括號，明寫了哪些資料種類。"""
    name = item.source_item_name or ""
    text = f"{name}　{getattr(item, 'requirement', None) or ''}"
    if len(name) >= 4 and name in submit:   # 名稱太短（例如「其他」）會對到別的地方，不看括號
        tail = submit.split(name, 1)[1]
        if tail[:1] in "（(":
            text += tail[:tail.find("）") + 1 if "）" in tail[:40] else tail.find(")") + 1]
    return [key for words, keys in _TEXT_KEYS if any(word in text for word in words) for key in keys]


# 功能 S-57、S-59、S-60、S-63、S-66、S-67、T-19｜共用程式
def chapter_order(program):
    """照簡章排（prospectus_toc）；排不出來時，01、02 固定在最前面，其餘依對應項目的最高加權由大到小排列。"""
    from app.services import prospectus_toc
    submit = _submit_text(program)
    item_keys = {id(item): set(item.category_keys or _inferred_keys(item.source_item_name)) for item in program.items}
    # 只補「沒有任何項目對到」的種類；已經有人工對好的不動（115 北商的競賽對在「其他」，不能被別項的說明文字搶走）
    taken = set().union(*item_keys.values()) if item_keys else set()
    for item in program.items:
        item_keys[id(item)] |= set(_text_keys(item, submit)) - taken

    def best_item(keys, code=""):
        # 自傳和讀書計畫共用同一個分類；簡章的繳交資料列了自傳、卻沒列讀書計畫時，讀書計畫不算在配分裡（北商資管）
        if code == "05" and "自傳" in submit and "計畫" not in submit and not any(
                "計畫" in f"{item.source_item_name or ''}{getattr(item, 'requirement', None) or ''}" for item in program.items):
            return None
        matched = [item for item in program.items if item_keys[id(item)] & set(keys)]
        return max(matched, key=lambda item: item.weight_percent or 0, default=None)

    def weight_of(keys, code):
        item = best_item(keys, code)
        return (item.weight_percent or 0) if item else 0

    # weight_item：這章算在哪個審查項目（設計評審 S4：目錄只寫「佔 30%」會讓人以為每章各佔 30%）
    # listed：簡章「繳交資料」有列這一章（例如臺中科大列了專題作品但沒有單獨配分），不能標成選放
    chapters = [{"code": code, "title": title, "keys": keys, "weight": weight_of(keys, code),
                 "weight_item": (best_item(keys, code).source_item_name if best_item(keys, code) else ""),
                 "listed": any(word in submit for word in _LISTED_WORDS.get(code, ()))}
                for code, title, keys in CHAPTERS]
    fixed, rest = chapters[:2], chapters[2:]
    rest.sort(key=lambda chapter: -chapter["weight"])  # sort 是穩定排序，同加權維持原本編號順序
    return prospectus_toc.arrange(program, fixed + rest)
