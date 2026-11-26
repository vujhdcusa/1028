"""學生二技正式志願。插大及舊學年度資料沿用原本的選擇紀錄。"""

from sqlalchemy import update

from app.extensions import db
from app.models import StudentTarget, User
from app.services.admission_service import published_programs
from app.services.transfer_exam import is_transfer

LIMIT = 5
FULL = "二技正式志願最多 5 個。請先移除一個，再新增。"
FULL_TARGETS = "目標校系最多 5 個。請先移除一個，再新增；專五上學期再排正式志願順序。"
RESOLVE = "請先從已選校系選出最多 5 個二技正式志願。"
NOT_FORMAL = "請先把這個校系加入目前的二技正式志願。"


def lock(student):
    """同一學生的志願寫入依序進行，SQLite 也會先取得寫入鎖。"""
    db.session.execute(update(User).where(User.id == student.id).values(id=User.id),
                       execution_options={"synchronize_session": False})


def rows(student, *, locked=False):
    query = StudentTarget.query.filter_by(student_id=student.id).order_by(
        StudentTarget.selected_at, StudentTarget.id)
    return query.populate_existing().with_for_update().all() if locked else query.all()


def current_program_ids():
    return {program.id for program in published_programs() if not is_transfer(program)}


def current(student, *, locked=False, targets=None, active_ids=None):
    ids = current_program_ids() if active_ids is None else active_ids
    if targets is None:
        targets = rows(student, locked=locked)
    active = [target for target in targets if target.rule_version_id in ids]
    return sorted(active, key=lambda target: (target.preference_rank is None, target.preference_rank or 0))


def rank(rows):
    for index, row in enumerate(rows, start=1):
        row.preference_rank = index


def display_rows(student, *, active_ids=None):
    targets = rows(student)
    formal = current(student, targets=targets, active_ids=active_ids)
    if len(formal) > LIMIT:
        return [(row, None) for row in targets]
    ids = {row.id for row in formal}
    return [(row, index) for index, row in enumerate(formal, 1)] + [
        (row, None) for row in targets if row.id not in ids
    ]


def formal_error(student, program, *, locked=False):
    if is_transfer(program):
        return None
    formal = current(student, locked=locked)
    if len(formal) > LIMIT:
        return RESOLVE
    if not any(row.rule_version_id == program.id for row in formal):
        return NOT_FORMAL
    return None
