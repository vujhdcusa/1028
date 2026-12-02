"""導師端：待審、已退回、已確認件數，以及「班上誰需要關心」預警。

預警每一項都帶「判斷依據」（寫出數字與門檻），只供導師參考，不自動通知學生、不給分。
缺曠只讀學生已確認的學期合計（AttendanceSummary），只在本機計算，不送任何外部 AI；
本檔不呼叫任何 AI。呼叫端要先用 students_for_teacher 限定本班學生。
"""

from datetime import datetime, timezone

from app.models import AttendanceSummary, AuditLog, LearningProfileOutput, PackageReview, StudentTarget
from app.services import graduation_check_service as check
from app.services.journey_service import CATEGORY_LABELS, build_journey

# 門檻是 Claude 的提議（2026-11-24），還沒有和科辦核對，畫面一律寫明門檻讓導師自己判斷。
ABSENCE_ALERT = 30      # 單一學期缺曠合計（節）
INACTIVE_DAYS = 14      # 幾天沒登入算久未登入
ABSENCE_ITEMS = ("曠課", "遲到", "事假", "病假", "生理假", "公假", "喪假")
CREDIT_ITEMS = ("required_credits", "elective_credits", "total_credits")
CREDIT_LABELS = {"required_credits": "必修學分", "elective_credits": "選修學分", "total_credits": "總學分"}
FLAG_LABELS = {
    "missing": "缺件", "credit": "畢業門檻有缺口", "absence": "缺曠合計偏高",
    "inactive": "久未登入", "returned_unchanged": "被退回未修改",
}


def _aware(value):
    if value is not None and value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def _latest_reviews(students):
    """每位學生、每個目標校系只取最新一筆送審。
    12-02 夜：只算還在志願序（或插大、舊學年度目標）的校系，和學生名單「等你確認」同一個範圍；
    移回收藏或取消的校系，送審只保留成歷史，不再算進導師的待辦件數。"""
    ids = [s.id for s in students]
    if not ids:
        return []
    active = {(row.student_id, row.rule_version_id) for row in
              StudentTarget.query.filter(StudentTarget.student_id.in_(ids), StudentTarget.is_favorite.is_(False))
              .with_entities(StudentTarget.student_id, StudentTarget.rule_version_id)}
    rows = (PackageReview.query.filter(PackageReview.student_id.in_(ids))
            .order_by(PackageReview.requested_at.desc(), PackageReview.id.desc()).all())
    seen, latest = set(), []
    for review in rows:
        key = (review.student_id, review.rule_version_id)
        if key not in seen and key in active:
            seen.add(key)
            latest.append(review)
    return latest


# 統計待審、退回、已確認的數量
# 讀寫的資料表：備審審查紀錄、學生升學目標
# 功能 T-02、T-04｜共用程式
def review_counts(students):
    counts = {"pending": 0, "returned": 0, "confirmed": 0}
    name = {"pending": "pending", "needs_revision": "returned", "confirmed": "confirmed"}
    for review in _latest_reviews(students):
        if review.status in name:
            counts[name[review.status]] += 1
    return counts


def _missing(student):
    keys = build_journey(student)["missing_categories"]
    if not keys:
        return None
    return "還沒有已確認的：" + "、".join(CATEGORY_LABELS.get(k, k) for k in keys)


def _credit(student, today):
    """畢業門檻有缺口：和導師首頁、名單、科主任頁同一份判定（graduation_check_service.student_status）。"""
    status = check.student_status(student, today=today)
    if status["key"] != "gap":
        return None
    return "；".join(row["text"] for row in status["gap_items"]) or None


def _absence(student):
    latest = (AttendanceSummary.query.filter_by(student_id=student.id)
              .order_by(AttendanceSummary.school_year.desc(), AttendanceSummary.semester.desc()).first())
    if latest is None:
        return None
    total = 0
    for label in ABSENCE_ITEMS:
        try:
            total += int((latest.totals or {}).get(label) or 0)
        except (TypeError, ValueError):
            continue
    if total < ABSENCE_ALERT:
        return None
    return f"{latest.school_year} 學年第 {latest.semester} 學期缺曠合計 {total} 節，達提醒門檻 {ABSENCE_ALERT} 節"


def _inactive(student, now):
    last = (AuditLog.query.filter_by(user_id=student.id, action="student.login")
            .order_by(AuditLog.created_at.desc()).first())
    if last is None:
        return "尚未登入過系統"
    days = (now - _aware(last.created_at)).days
    if days >= INACTIVE_DAYS:
        return f"距離上次登入已 {days} 天，達提醒門檻 {INACTIVE_DAYS} 天"
    return None


def _returned_unchanged(student, now):
    reviews = [r for r in _latest_reviews([student]) if r.status == "needs_revision"]
    worst = None
    for review in reviews:
        since = _aware(review.reviewed_at or review.requested_at)
        edited = (LearningProfileOutput.query
                  .filter(LearningProfileOutput.student_id == student.id,
                          LearningProfileOutput.output_type == "autobiography",
                          LearningProfileOutput.created_at > since.replace(tzinfo=None)).first())
        if edited is None:
            days = (now - since).days
            worst = days if worst is None else max(worst, days)
    if worst is None:
        return None
    return f"導師退回後已 {worst} 天，學生還沒有存新版自傳"


# 讀寫的資料表：缺曠學期合計、操作稽核紀錄、證照成果、課程規劃版本、課程與成績紀錄、學習歷程產出、備審審查紀錄、學習歷程成果……
# 功能 T-02、T-04、T-12｜共用程式
def build(students, today=None, now=None):
    """回傳 [{student, flags: [{key, label, basis}]}]，只列有預警的學生，預警多的在前。"""
    now = now or datetime.now(timezone.utc)
    today = check.check_today() if today is None else today
    result = []
    for student in students:
        checks = (("missing", _missing(student)), ("credit", _credit(student, today)),
                  ("absence", _absence(student)), ("inactive", _inactive(student, now)),
                  ("returned_unchanged", _returned_unchanged(student, now)))
        flags = [{"key": key, "label": FLAG_LABELS[key], "basis": basis} for key, basis in checks if basis]
        if flags:
            result.append({"student": student, "flags": flags})
    result.sort(key=lambda row: -len(row["flags"]))
    return result
