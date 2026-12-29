"""學生二技志願序與收藏。插大及舊學年度資料沿用原本的選擇紀錄。

12-02 使用者定案：
- 收藏（StudentTarget.is_favorite=True）：不設上限，隨時加、隨時移除，只代表「喜歡、想看看」。
- 志願序（is_favorite=False）：二技最多 LIMIT 所、有先後順序，只有志願序裡的學校能產生備審與自傳、送給導師。
- LIMIT 是系統規則（保護導師審閱量），不是簡章規定；指導老師說過「不能限制學生的選擇」，所以收藏不設上限。
"""

from sqlalchemy import update

from app.extensions import db
from app.models import StudentTarget, User
from app.services.admission_service import published_programs
from app.services.transfer_exam import is_transfer

LIMIT = 5
FULL = "志願序最多 5 所（本系統的規則，讓導師審得完，不是簡章規定），請先移除一所，或先留在收藏。"
FULL_TARGETS = FULL  # 舊名稱；12-02 起每個年級都叫志願序、都能排序
RULE_NOTE = "志願序最多 5 所是本系統的規則（讓導師審得完），不是簡章規定；收藏不限數量。簡章另有規定的會寫在各校的「報名限制」，例如技優甄審全部學校合計最多報 5 個校系。"
RESOLVE = "請先從已選校系選出最多 5 所放進志願序。"
NOT_FORMAL = ("這所學校不在志願序裡（在收藏或已移除），不能產生備審、也不能送導師審。"
              "之前產生的備審與自傳都保留成歷史紀錄，看得到；要送審請先把它加入志願序。")


# 讀寫的資料表：使用者帳號
# 功能 S-45、S-57、S-59、S-69｜共用程式
def lock(student):
    """同一學生的志願寫入依序進行，SQLite 也會先取得寫入鎖。"""
    db.session.execute(update(User).where(User.id == student.id).values(id=User.id),
                       execution_options={"synchronize_session": False})


# 讀出學生的目標校系清單
# 讀寫的資料表：學生升學目標
# 很多功能都會用到（共 29 個功能），改這裡會影響全站，改之前先跑完整測試
def rows(student, *, locked=False):
    query = StudentTarget.query.filter_by(student_id=student.id).order_by(
        StudentTarget.selected_at, StudentTarget.id)
    return query.populate_existing().with_for_update().all() if locked else query.all()


# 目前已發布可選的校系
# 讀寫的資料表：招生規則版本
# 很多功能都會用到（共 29 個功能），改這裡會影響全站，改之前先跑完整測試
def current_program_ids():
    return {program.id for program in published_programs() if not is_transfer(program)}


# 讀寫的資料表：招生規則版本、學生升學目標
# 很多功能都會用到（共 29 個功能），改這裡會影響全站，改之前先跑完整測試
def current(student, *, locked=False, targets=None, active_ids=None):
    """志願序：本學年度二技、不是收藏的目標，照 preference_rank 排。"""
    ids = current_program_ids() if active_ids is None else active_ids
    if targets is None:
        targets = rows(student, locked=locked)
    active = [target for target in targets if target.rule_version_id in ids and not target.is_favorite]
    return sorted(active, key=lambda target: (target.preference_rank is None, target.preference_rank or 0))


# 讀寫的資料表：招生規則版本、學生升學目標
# 功能 S-55、S-56｜共用程式
def favorites(student, *, locked=False, targets=None, active_ids=None):
    """收藏：本學年度二技、標成收藏的目標，照加入時間排。"""
    ids = current_program_ids() if active_ids is None else active_ids
    if targets is None:
        targets = rows(student, locked=locked)
    return [target for target in targets if target.rule_version_id in ids and target.is_favorite]


# 讀寫的資料表：招生規則版本、學生升學目標
def split_over_limit(student):
    """志願序超過 LIMIT 所時，依原本順序前 LIMIT 所留在志願序（重新編 1～LIMIT），其餘移到收藏。回傳移到收藏的筆數。"""
    formal = current(student)
    for row in formal[LIMIT:]:
        row.is_favorite = True
        row.preference_rank = None
    rank(formal[:LIMIT])
    return max(0, len(formal) - LIMIT)


# 依順序重新編排目標校系的志願序
# 功能 S-45、S-57、S-59｜共用程式
def rank(rows):
    for index, row in enumerate(rows, start=1):
        row.preference_rank = index


# 讀寫的資料表：招生規則版本、學生升學目標
# 功能 F-17、F-19、F-20、S-12、S-57、S-63、S-64、S-65、S-66、S-67、S-68、T-10｜共用程式
def display_rows(student, *, active_ids=None):
    """導師、主任與各校備審進度看到的目標：志願序＋插大＋舊學年度，不含收藏。"""
    targets = [row for row in rows(student) if not row.is_favorite]
    formal = current(student, targets=targets, active_ids=active_ids)
    if len(formal) > LIMIT:
        return [(row, None) for row in targets]
    ids = {row.id for row in formal}
    return [(row, index) for index, row in enumerate(formal, 1)] + [
        (row, None) for row in targets if row.id not in ids
    ]


# 加入正式志願前的檢查（例如數量上限），有問題回傳原因
# 讀寫的資料表：招生規則版本、學生升學目標
# 功能 S-57、S-59、S-60、S-66、S-67、S-69｜共用程式
def formal_error(student, program, *, locked=False):
    if is_transfer(program):
        return None
    formal = current(student, locked=locked)
    if len(formal) > LIMIT:
        return RESOLVE
    if not any(row.rule_version_id == program.id for row in formal):
        return NOT_FORMAL
    return None
