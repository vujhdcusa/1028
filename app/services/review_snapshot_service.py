"""導師確認備審（規格 10.3、10.4）：送審時存快照，確認與撤回都寫操作紀錄。

- 學生按「請導師確認」：把當下的事實清單、自傳版本、完成度存進 PackageReview.snapshot_json。
  還在等導師時再按一次，會更新同一筆的快照；導師確認過或請學生修改後再送，會新增一筆。
- 導師確認的是那一份快照；學生之後再改資料，快照不變（舊的確認紀錄保留）。
- 確認、請學生修改、撤回確認都寫進 audit_logs，撤回要填原因；紀錄裡不放學生原文。
- 送審後自傳又存了新版：不能確認（要請學生重新送審），仍可「需要修改」（2026-11-18 併入組員 46531f2）。
"""

from datetime import datetime, timezone

from sqlalchemy import func, update

from app.extensions import db
from app.models import AuditLog, Notification, PackageReview
from app.services import audit_service, autobiography_service
from app.services.gap_service import analyze_gap
from app.services.package_service import latest_review
from app.services.teacher_scope import advisors_for_student


# 保留學生送審當時的內容，讓導師核對對應版本。
# 讀寫的資料表：證照成果、課程與成績紀錄、學習歷程產出、學習歷程成果
# 功能 S-57、S-59｜共用程式
def build_snapshot(student, program):
    draft = autobiography_service.latest_draft(student, program)
    evidence_package = autobiography_service.build_evidence_package(student, program)
    return {
        "facts": evidence_package["items"],
        "evidence_package": evidence_package,
        "autobiography": ({"output_id": draft.id, "version": autobiography_service.version_of(draft)}
                          if draft else None),
        "readiness": analyze_gap(student, program)["readiness"],
        "program": {"id": program.id, "school_name": program.school_name, "department_name": program.department_name},
        "taken_at": datetime.now(timezone.utc).isoformat(),
    }


def _fingerprint(snapshot):
    """比對用：送審的事實文字（不管順序）與自傳是哪一份、第幾版。"""
    snapshot = snapshot or {}
    auto = snapshot.get("autobiography") or {}
    texts = sorted(str(fact.get("text", "")) for fact in snapshot.get("facts", []))
    return texts, auto.get("output_id"), auto.get("version")


# 讀寫的資料表：證照成果、課程與成績紀錄、學習歷程產出、備審審查紀錄、學習歷程成果
# 功能 S-59｜共用程式
def unchanged_since_revision(student, program):
    """導師退回（需要修改）後，資料與自傳都沒變就不能重送（走查 P-12，2026-11-25）。"""
    review = latest_review(student, program)
    if not review or review.status != "needs_revision":
        return False
    return _fingerprint(build_snapshot(student, program)) == _fingerprint(review.snapshot_json)


# 讀寫的資料表：證照成果、課程與成績紀錄、學習歷程產出、學習歷程成果
# 功能 S-57｜共用程式
def changed_since_sent(student, program, review):
    """送審後資料或自傳有沒有變（走查 P1-10，2026-11-25）：剛送出、沒有新修改時不要再出現「送出新的一版」。"""
    if not review or not review.snapshot_json:
        return True
    return _fingerprint(build_snapshot(student, program)) != _fingerprint(review.snapshot_json)


# 讀寫的資料表：導師班級關係、使用者帳號、使用者身分組
# 功能 S-59｜共用程式
def review_teachers(student):
    """沿用現行班級權限規則，取得所有啟用中的導師；同一老師不重複。"""
    return advisors_for_student(student)


# 讀寫的資料表：導師班級關係、使用者帳號、使用者身分組
# 功能 S-59｜共用程式
def review_recipients(student):
    """送審要通知誰：一般學生是班級導師；沒有班級的延畢生改成科主任、副主任（2026-11-29）。"""
    from app.services import deferred_graduation
    if deferred_graduation.handled_by_chief(student):
        return deferred_graduation.handlers()
    return review_teachers(student)


# 讀寫的資料表：操作稽核紀錄、導師班級關係、證照成果、課程與成績紀錄、學習歷程產出、通知、備審審查紀錄、學習歷程成果……
# 功能 S-59｜共用程式
def request_review(student, program):
    """學生送審；回傳這次的 PackageReview。"""
    snapshot = build_snapshot(student, program)
    review = latest_review(student, program)
    if not review or review.status != "pending":
        review = PackageReview(student_id=student.id, rule_version_id=program.id, status="pending")
        db.session.add(review)
    review.comment = None  # 12-28 T-11：導師收回過的舊建議不要留給重新送審的內容
    review.snapshot_json = snapshot
    review.readiness_percent = snapshot["readiness"]
    review.requested_at = datetime.now(timezone.utc)
    db.session.flush()
    audit_service.record(student, "package_review.request", "package_review", review.id,
                         detail={"program_id": program.id})
    from app.services import deferred_graduation
    recipients = review_recipients(student)
    if deferred_graduation.handled_by_chief(student):
        # 延畢生沒有導師：改通知科主任、副主任代替導師確認（2026-11-29）
        link = f"/staff/students/{student.id}#targets"
        message = f"延畢生 {student.display_name} 已送出 {program.school_name} {program.department_name} 的備審資料，請代替導師確認。"
    else:
        link = f"/teacher/students/{student.id}#teacher-target-{program.id}"
        message = f"{student.display_name} 已送出 {program.school_name} {program.department_name} 的備審資料，請確認。"
    for teacher in recipients:
        db.session.add(Notification(recipient_id=teacher.id, message=message[:255], link=link))
    db.session.commit()
    return review


# 送審過的經歷不能刪（規格 M10）；學生看到的說明
LOCKED_MESSAGE = "這筆已經送導師確認，不能刪除；如果內容有誤，請修改後再送一次。"


# 讀寫的資料表：備審審查紀錄
# 功能 S-38、S-44｜共用程式
def submitted_portfolio_ids(student_id):
    """出現在這位學生任何一份送審快照裡的經歷編號（不論導師確認了沒有）。"""
    ids = set()
    for review in PackageReview.query.filter_by(student_id=student_id):
        for fact in (review.snapshot_json or {}).get("facts", []):
            kind, _, value = str(fact.get("evidence_id", "")).partition(":")
            if kind == "portfolio" and value.isdigit():
                ids.add(int(value))
    return ids


# 讀寫的資料表：備審審查紀錄
# 功能 S-38、S-44｜共用程式
def is_submitted(portfolio):
    """經歷送審過（導師確認快照，或舊流程的 PortfolioSubmission）就不能刪；它的佐證也一樣。"""
    return bool(portfolio.submissions) or portfolio.id in submitted_portfolio_ids(portfolio.student_id)


# 功能 T-10｜共用程式
def snapshot_diff(new, old):
    """兩份快照的事實差異：新增了哪些、少了哪些（比較文字）。"""
    new_texts = [fact["text"] for fact in (new or {}).get("facts", [])]
    old_texts = [fact["text"] for fact in (old or {}).get("facts", [])]
    return {
        "added": [text for text in new_texts if text not in old_texts],
        "removed": [text for text in old_texts if text not in new_texts],
    }


# 讀寫的資料表：備審審查紀錄
# 功能 T-10｜共用程式
def previous_confirmed(review):
    """同一位學生、同一個校系，在這次之前最近一次導師確認的送審。"""
    return (PackageReview.query.filter(
        PackageReview.student_id == review.student_id,
        PackageReview.rule_version_id == review.rule_version_id,
        PackageReview.status == "confirmed",
        PackageReview.id < review.id,
    ).order_by(PackageReview.id.desc()).first())


# 讀寫的資料表：備審審查紀錄
def confirmed_facts(student, program):
    """最近一次導師確認的快照事實；給 AI 與導師摘要引用。沒有確認過回傳 None。"""
    review = (PackageReview.query.filter_by(student_id=student.id, rule_version_id=program.id, status="confirmed")
              .order_by(PackageReview.id.desc()).first())
    return review.snapshot_json.get("facts", []) if review and review.snapshot_json else None


def _log(actor, action, review, **detail):
    db.session.add(AuditLog(user_id=actor.id, action=action, target_type="package_review", target_id=review.id,
                            detail_json={"student_id": review.student_id, "program_id": review.rule_version_id,
                                         "status": review.status, **detail}))


# 功能 F-20、T-09｜共用程式
class ReviewChanged(ValueError):
    """導師要處理的送審已經處理過、有更新的一筆，或學生剛更新了內容。訊息是給導師看的中文。"""

    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


# 導師頁用代碼顯示提示（不把網址裡的文字直接放進頁面）
NOTICES = {
    "done": "這份送審已經處理過了，請重新整理頁面。",
    "newer": "學生已經送出新的送審，這一筆不能再變更，請處理最新的那一筆。",
    "changed": "學生剛更新了送審內容，請先看新的內容再確認。",
    "no_autobiography": "學生還沒有自傳，不能確認；請選「需要修改」，請學生先寫好自傳再重新送審。",
    "autobiography_changed": "學生送審後自傳又存了新版本，不能確認舊的那份；請選「需要修改」請學生重新送審。",
}


# 讀寫的資料表：學習歷程產出
# 功能 F-20、T-09、T-10｜共用程式
def autobiography_changed(review):
    """送審後自傳有沒有存出新版（組員 46531f2）：快照記的版本不是目前最新版就算。"""
    submitted = ((review.snapshot_json or {}).get("autobiography") or {}).get("output_id")
    latest = autobiography_service.latest_draft(review.student, review.program)
    return submitted != (latest.id if latest else None)


def _check_latest(review):
    newest = latest_review(review.student, review.program)
    if newest and newest.id != review.id:
        raise ReviewChanged("newer", NOTICES["newer"])


# 讀寫的資料表：操作稽核紀錄、學習歷程產出、通知、備審審查紀錄
# 功能 F-20、T-09｜共用程式
def decide(review, teacher, decision, comment, seen_taken_at=None, autobiography_viewed=None, reviewer_label="導師"):
    """導師確認（confirmed）或請學生修改（needs_revision）。

    seen_taken_at：導師頁面上看到的快照時間。學生在導師開頁後又更新送審時會不一樣，就擋下來，
    避免導師確認到自己沒看過的內容。
    """
    if review.status != "pending":
        raise ReviewChanged("done", NOTICES["done"])
    _check_latest(review)
    if (review.snapshot_json or {}).get("taken_at", "") != (seen_taken_at or ""):
        raise ReviewChanged("changed", NOTICES["changed"])
    if decision == "confirmed" and autobiography_service.latest_draft(review.student, review.program) is None:
        raise ReviewChanged("no_autobiography", NOTICES["no_autobiography"])
    if decision == "confirmed" and autobiography_changed(review):
        raise ReviewChanged("autobiography_changed", NOTICES["autobiography_changed"])
    # 11-24 競態修正（原在 ai-wt-story 未提交，11-27 移植）：兩位導師同時決定時只有第一個生效。
    # 用「狀態仍是 pending、快照時間沒變」當條件更新，更新到 0 筆就代表別人先決定了。
    taken_at = PackageReview.snapshot_json["taken_at"].as_string()
    result = db.session.execute(
        update(PackageReview)
        .where(
            PackageReview.id == review.id,
            PackageReview.status == "pending",
            func.coalesce(taken_at, "") == (seen_taken_at or ""),
        )
        .values(
            status=decision,
            comment=comment or None,
            # 導師自己選有沒有看自傳；只記是／否，不存自傳內容。沒有勾選就是「未檢視」，不擋任何流程
            autobiography_viewed=bool(autobiography_viewed),
            teacher_id=teacher.id,
            reviewed_at=datetime.now(timezone.utc),
        )
        .execution_options(synchronize_session=False)
    )
    if result.rowcount != 1:
        db.session.rollback()
        db.session.refresh(review)
        code = "done"
        if review.status == "pending":
            _check_latest(review)
            if (review.snapshot_json or {}).get("taken_at", "") != (seen_taken_at or ""):
                code = "changed"
        raise ReviewChanged(code, NOTICES[code])
    db.session.refresh(review)
    _log(teacher, "package_review.confirm" if decision == "confirmed" else "package_review.needs_revision", review,
         autobiography_viewed=review.autobiography_viewed)
    result = "已確認" if decision == "confirmed" else "建議修改"
    db.session.add(Notification(
        recipient_id=review.student_id,
        message=f"{reviewer_label}{result}你送審的 {review.program.school_name} {review.program.department_name} 備審資料。"[:255],
        link=f"/student/package-reviews/{review.id}/result",
    ))
    db.session.commit()


# 讀寫的資料表：操作稽核紀錄、備審審查紀錄
# 功能 T-09｜共用程式
def withdraw(review, teacher, reason):
    """導師按錯時撤回確認：回到等待確認，原本的確認紀錄保留在 audit_logs。

    12-28 大測試 T-11：「請學生修改」也能收回（學生重新送審前）。不用寫原因；原本的建議留在 comment，
    讓導師改完再送；收回的內容記在 audit_logs，並通知學生先不用照改。
    """
    if review.status == "needs_revision":
        _check_latest(review)
        review.status = "pending"
        review.reviewed_at = None
        _log(teacher, "package_review.withdraw", review, reason="收回修改建議", withdrawn_comment=review.comment)
        db.session.add(Notification(
            recipient_id=review.student_id,
            message=f"導師收回了對 {review.program.school_name} {review.program.department_name} 備審資料的修改建議，會重新回覆你。"[:255],
            link=f"/student/package-reviews/{review.id}/result",
        ))
        db.session.commit()
        return
    if review.status != "confirmed":
        raise ValueError("這份送審還沒有被確認，不需要撤回。")
    if not reason:
        raise ValueError("撤回確認時，請寫下原因。")
    _check_latest(review)  # 學生已經送了新的一筆時，不能再把舊的改回等待中（會變成兩筆等待確認）
    review.status = "pending"
    review.teacher_id = teacher.id
    review.reviewed_at = datetime.now(timezone.utc)
    _log(teacher, "package_review.withdraw", review, reason=reason[:500])
    db.session.commit()


