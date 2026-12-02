"""學生端的使用限制：年級（看得到但不能用）。規格第 10.4、10.5 節。

- 沒有入學學年度就不知道年級：擋下並請學生先補，不猜年級。
- 不能填寫比目前年級更高的成績或經歷。
- 備審送導師檢查要到 MIN_REVIEW_GRADE（預設專五）；實習履歷到 INTERNSHIP_SHARE_GRADE（預設專四）導師才看得到；更低年級只能自己看、自己存。
- 目標校系不限所數；最新學年度與舊學年度分開列出。
"""

from datetime import date

from flask import current_app

from app.models import StudentTarget
from app.services.admission_service import published_programs
from app.services.journey_service import GRADE_LABELS, academic_year_of, current_grade, grade_for

# 入學學年度由系統管理者匯入（主持人 2026-10-10 決定），學生不能自己填
MISSING_ADMISSION_YEAR = "系統還沒有你的入學學年度，沒辦法判斷你現在幾年級。請聯絡系統管理者補上入學學年度。"


# 學生的入學年度
# 很多功能都會用到（共 44 個功能），改這裡會影響全站，改之前先跑完整測試
def admission_year_of(student):
    profile = student.student_profile
    return profile.admission_year if profile else None


# 學生目前的年級
# 很多功能都會用到（共 41 個功能），改這裡會影響全站，改之前先跑完整測試
def grade_of(student, today=None):
    return current_grade(admission_year_of(student), today)


# 功能 S-12、S-31、S-36、S-38、S-45、S-53、S-57、S-59、S-66、S-67、S-68、S-69｜共用程式
def grade_block_reason(student, today=None):
    """沒有入學學年度時回傳提示文字；可以判斷年級時回傳 None。"""
    return MISSING_ADMISSION_YEAR if grade_of(student, today) is None else None


# 功能 S-12、S-45、S-53、S-57、S-59、S-66、S-67、S-68、S-69｜共用程式
def review_block_reason(student, today=None):
    """送審、產生自傳前的檢查。回傳提示文字，或 None（可以使用）。"""
    reason = grade_block_reason(student, today)
    if reason:
        return reason
    minimum = current_app.config.get("MIN_REVIEW_GRADE", 5)
    grade = grade_of(student, today)
    if grade < minimum:
        return (f"你現在是{GRADE_LABELS[grade]}，可以先看目標校系的要求和還缺什麼；"
                f"送導師確認和用 AI 寫自傳，要到{GRADE_LABELS[minimum]}才能使用。")
    return None


# 功能 S-12、S-45、S-53、S-66、S-67、S-68、S-69｜共用程式
def autobiography_block_reason(student, today=None):
    """生成自傳前的檢查：年級到 AUTOBIOGRAPHY_OPEN_GRADE 才開放，也要過送審的檢查。回傳提示文字，或 None。"""
    reason = grade_block_reason(student, today)
    if reason:
        return reason
    opening = current_app.config.get("AUTOBIOGRAPHY_OPEN_GRADE", 5)
    grade = grade_of(student, today)
    # 年級不到時先講自傳何時開放；不能用送審的說明，那句寫的是「專二」會誤導（10-28 審查）
    if grade < opening:
        return (f"你現在是{GRADE_LABELS[grade]}，先把五年的拼圖收集起來；"
                f"生成自傳要到{GRADE_LABELS[opening]}才開放。")
    return review_block_reason(student, today)


# 功能 S-12、S-45、S-66、S-67｜共用程式
def review_open_note(student, today=None):
    """生成自傳的年級還沒到時，回傳一句短說明（例如「專五開放生成自傳」）；可以用就回傳 None。"""
    if autobiography_block_reason(student, today) is None:
        return None
    if grade_of(student, today) is None:
        return MISSING_ADMISSION_YEAR
    opening = current_app.config.get("AUTOBIOGRAPHY_OPEN_GRADE", 5)
    return f"{GRADE_LABELS[opening]}開放生成自傳"


# 功能 S-45、S-48、S-49、S-57、S-63、S-64、S-65、S-66、S-67、S-68｜共用程式
def can_rank_preferences(student, today=None):
    """能不能排志願序。12-02 使用者定案：每個年級都能排（PREFERENCE_RANK_GRADE 預設 1）。"""
    grade = grade_of(student, today)
    return grade is not None and grade >= current_app.config.get("PREFERENCE_RANK_GRADE", 1)


# 功能 S-25、T-07、T-12、T-13、T-14、T-15、T-16｜共用程式
def internship_share_note(student, today=None):
    """實習履歷還不能給導師看時回傳說明（例如「專四開放給導師查看實習履歷」）；可以就回傳 None。（11-26）"""
    grade = grade_of(student, today)
    if grade is None:
        return MISSING_ADMISSION_YEAR
    opening = current_app.config.get("INTERNSHIP_SHARE_GRADE", 4)
    if grade < opening:
        return f"{GRADE_LABELS[opening]}開放給導師查看實習履歷"
    return None


# 功能 S-31、S-36、S-38｜共用程式
def check_record_year(student, school_year, today=None):
    """填成績、經歷時，年級不能比現在高。年級可以是 1～5 或民國學年度；有問題時丟 ValueError。"""
    reason = grade_block_reason(student, today)
    if reason:
        raise ValueError(reason)
    if school_year is None:
        return
    grade = grade_for(school_year, admission_year_of(student))
    now = grade_of(student, today)
    if grade is not None and grade > now:
        raise ValueError(f"你現在是{GRADE_LABELS[now]}，還不能填{GRADE_LABELS[grade]}的資料。"
                         "高年級的內容可以先看，等升上去再填。")
    if grade is None and school_year > 5 and school_year > academic_year_of(today or date.today()):
        raise ValueError(f"{school_year} 學年度還沒到，請確認學年度。")


# 讀寫的資料表：招生規則版本、學生升學目標
# 功能 C-11、S-45、T-02、T-03、T-04、T-05、T-06、T-07、T-09｜共用程式
def target_slots(student):
    """最新學年度與舊學年度的目標（志願序與插大）；收藏另外放在 favorites，不算目標（12-02）。"""
    newest = {program.id for program in published_programs()}
    targets = StudentTarget.query.filter_by(student_id=student.id).order_by(StudentTarget.selected_at).all()
    current = [t for t in targets if t.rule_version_id in newest and not t.is_favorite]
    return {
        "used": len(current),
        "current": current,
        "old": [t for t in targets if t.rule_version_id not in newest and not t.is_favorite],
        "favorites": [t for t in targets if t.rule_version_id in newest and t.is_favorite],
        # 12-02 技優 116 更新：舊學年度的收藏原本哪裡都看不到，另外列出（只給學生端「舊學年度的目標校系」用）
        "old_favorites": [t for t in targets if t.rule_version_id not in newest and t.is_favorite],
    }
