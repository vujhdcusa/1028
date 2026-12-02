# 送審與審查：導師給意見、科辦做審查決定（通過、要修改、退回），並留紀錄
# 處理審查分派、意見、決定與修改版本。
from flask import abort

from app.extensions import db
from app.models import ProjectReviewResult, ProjectRevisionRecord, SubmissionAssignment, TeacherReviewFeedback, PortfolioSubmission


# 讀寫的資料表：送審教師分派
def assign_submission(submission, teacher):
    if teacher.role != "teacher":
        raise PermissionError("only teachers can receive review assignments")
    assignment = SubmissionAssignment(submission=submission, teacher=teacher)
    db.session.add(assignment)
    return assignment


# 功能 T-08｜共用程式
def can_teacher_review(submission, teacher):
    return any(item.teacher_id == teacher.id for item in submission.assignments)


# 記錄導師對送審內容的意見
# 讀寫的資料表：教師審查意見
# 功能 T-08｜共用程式
def record_teacher_feedback(submission, teacher, comment):
    if teacher.role != "teacher" or not can_teacher_review(submission, teacher):
        raise PermissionError("only an assigned teacher can submit feedback")
    comment = (comment or "").strip()
    if not comment:
        raise ValueError("feedback comment is required")
    feedback = TeacherReviewFeedback(
        submission_id=submission.id,
        teacher_id=teacher.id,
        comment=comment,
    )
    db.session.add(feedback)
    return feedback


# 記錄科辦或管理員的審查結果
# 讀寫的資料表：專題審查結果、專題修正紀錄
# 功能 F-18｜共用程式
def record_review_result(submission, actor, decision, comment=None, revision_items=None):
    if actor.role not in {"staff", "admin"}:
        raise PermissionError("only staff or admin can record the common result")
    if decision not in {"approved", "needs_revision", "rejected"}:
        raise ValueError("invalid review decision")
    if decision in {"needs_revision", "rejected"} and not (comment or "").strip():
        raise ValueError("退回或補正時請填寫原因")
    result = ProjectReviewResult(submission=submission, recorded_by=actor, decision=decision, comment=comment)
    db.session.add(result)
    submission.status = decision
    for issue in revision_items or []:
        result.revision_records.append(ProjectRevisionRecord(submission=submission, issue=issue))
    return result


# 讀寫的資料表：成果送審版本
def create_revision(submission):
    revision = PortfolioSubmission(
        portfolio_id=submission.portfolio_id,
        version_no=submission.version_no + 1,
        previous_submission=submission,
        status="draft",
    )
    db.session.add(revision)
    return revision
