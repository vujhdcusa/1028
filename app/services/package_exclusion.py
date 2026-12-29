"""學生選擇「不放進備審」的資料（導師 2026-11-12）。

- 成績、證照、經歷每一筆都有 excluded_from_package；學生標了之後，那一筆不進自傳事實、
  不進備審 Word、不算進準備度與佐證清單。
- 簡章規定必備的類別不能排除。「必備」的判斷只看簡章資料，不自己猜：
  1. 校系把成績列為評分項目 → 歷年成績單是必備文件，成績不能排除。
  2. 項目名稱或要求說明寫明「必繳／必備／必附」→ 該項目對應的類別不能排除。
- 標記存在資料本身（不分校系）；實際要不要放，依每個校系的必備類別決定，
  所以同一筆成績可能在甲校系被排除、在規定必備的乙校系仍然放入。
"""

import re

from app.services.journey_service import LEARNING_OUTCOME_CATEGORIES

REQUIRED_WORDS = re.compile(r"必繳|必備|必附")
PROJECT_PATTERN = re.compile(r"專題|作品")

REQUIRED_REASON = "簡章規定必備"


# 很多功能都會用到（共 36 個功能），改這裡會影響全站，改之前先跑完整測試
def required_keys(program):
    """這個校系簡章規定必備、學生不能排除的資料類別。"""
    keys = set()
    for item in program.items:
        if not item.is_required:
            continue
        item_keys = item.category_keys
        if "grades" in item_keys:
            keys.add("grades")
        if REQUIRED_WORDS.search(f"{item.source_item_name or ''}{item.requirement or ''}"):
            keys.update(item_keys)
    return keys


# 功能 C-06、C-28、F-20、S-19、S-25、S-36、S-48、S-49、S-53、S-57、S-59、S-60｜共用程式
# 功能 S-61、S-63、S-64、S-65、S-66、S-67、S-68、S-69、T-12、T-19｜共用程式
def portfolio_keys(record):
    """一筆經歷算在哪些類別：自己的類別；實習、學習檔案再加專題作品，獎狀再加競賽；標題含「專題／作品」也加專題作品。"""
    keys = {record.category}
    if record.category in LEARNING_OUTCOME_CATEGORIES:
        keys.add("project")
    if record.category == "award":
        keys.add("competition")
    if PROJECT_PATTERN.search(record.title or ""):
        keys.add("project")
    return keys


# 備審 Word 的章節：每一筆經歷只放進一個主要章節（走查 W1：標題含「專題」的競賽原本會在 07、08 兩章重複出現）。
# 競賽、獎狀 → 07；專題、實習、學習檔案 → 08；活動、幹部 → 09；服務學習 → 10。
# 12-17：照簡章排目錄時，實習和幹部可能自己一章（31、32），所以實習有自己的代號；原本十章的 08 兩種都收。
CHAPTER_PRIMARY_KEY = {"competition": "competition", "award": "competition", "project": "project",
                       "internship": "internship", "coursework": "project", "activity": "activity",
                       "leadership": "leadership", "service": "service"}


# 功能 S-57、S-59、S-60、S-63、S-66、S-67、T-19｜共用程式
def chapter_keys(record):
    """這筆經歷在備審 Word 裡歸哪一章（用章節的類別代號表示）。分類不屬於任何章節時，才用 portfolio_keys 補位。"""
    primary = CHAPTER_PRIMARY_KEY.get(record.category)
    return {primary} if primary else portfolio_keys(record)


# 功能 S-19、S-53、S-57、S-59、S-60、S-63、S-64、S-65、S-66、S-67、S-68、S-69｜共用程式
# 功能 T-19｜共用程式
def is_kept(record, keys, required):
    """這一筆要不要放進這個校系的備審。keys：這筆資料所屬類別；required：required_keys(program)。"""
    return not record.excluded_from_package or bool(set(keys) & set(required))


# 功能 S-19、S-53、S-57、S-59、S-60、S-63、S-64、S-65、S-66、S-67、S-68、S-69｜共用程式
# 功能 T-19｜共用程式
def keep_courses(courses, required):
    return [course for course in courses if is_kept(course, ("grades",), required)]


# 功能 S-19、S-53、S-57、S-59、S-60、S-63、S-64、S-65、S-66、S-67、S-68、S-69｜共用程式
# 功能 T-19｜共用程式
def keep_credentials(credentials, required):
    return [credential for credential in credentials if is_kept(credential, ("credential",), required)]


# 功能 S-19、S-53、S-57、S-59、S-60、S-63、S-64、S-65、S-66、S-67、S-68、S-69｜共用程式
# 功能 T-19｜共用程式
def keep_portfolios(records, required):
    return [record for record in records if is_kept(record, portfolio_keys(record), required)]


# 功能 S-61｜共用程式
def locking_programs(programs, keys):
    """學生的目標校系中，哪些規定這類資料必備。"""
    return [program for program in programs if set(keys) & required_keys(program)]


# 功能 S-61｜共用程式
def lock_state(programs, keys):
    """畫面用：locked＝每個目標校系都規定必備（不能排除）；programs＝規定必備的校系。"""
    locking = locking_programs(programs, keys)
    return {"locked": bool(programs) and len(locking) == len(programs), "programs": locking}
