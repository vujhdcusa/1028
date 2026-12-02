
# 【這個檔案有哪些功能】報告時在 Antigravity 按 Ctrl+Shift+F 搜尋編號（例如 S-06）就能找到畫面、程式、資料表三層。
#   T-08 我的審查清單（/teacher/reviews）
# 每個函式上方都有「┌ … 現場要改的話」說明：先看那段，再照著改。
# 接收導師審查操作，將表單動作交給審查流程處理。
from flask import Blueprint, abort, redirect, render_template, request, url_for

from app.extensions import db
from app.models import PortfolioSubmission, SubmissionAssignment, TeacherReviewFeedback
from app.routes.main import get_current_user, role_required
from app.services.review_service import record_teacher_feedback


review_bp = Blueprint("review", __name__)


def feedback_by_submission(submission_ids):
    feedback_map = {}
    if not submission_ids:
        return feedback_map
    feedback_items = (
        TeacherReviewFeedback.query.filter(TeacherReviewFeedback.submission_id.in_(submission_ids))
        .order_by(TeacherReviewFeedback.created_at.asc())
        .all()
    )
    for feedback in feedback_items:
        feedback_map.setdefault(feedback.submission_id, []).append(feedback)
    return feedback_map


# ┌ 我的審查清單
# │ 這是什麼：使用者打開就會看到的頁面
# │ 網址：GET /teacher/reviews
# │ 誰能用：導師（看上面的 @role_required）
# │ 畫面檔：app/templates/review_queue.html
# │ 讀寫的資料表：送審教師分派（SubmissionAssignment）、教師審查意見（TeacherReviewFeedback）
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/review_queue.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 T-08 我的審查清單｜程式
@review_bp.get("/teacher/reviews")
@role_required("teacher")
def teacher_reviews():
    user = get_current_user()
    assignments = (
        SubmissionAssignment.query.filter_by(teacher_id=user.id)
        .order_by(SubmissionAssignment.assigned_at.desc())
        .all()
    )
    # 顯示畫面：app/templates/review_queue.html
    return render_template(
        "review_queue.html",
        user=user,
        assignments=assignments,
        feedback_by_submission=feedback_by_submission([item.submission_id for item in assignments]),
    )


# ┌ 送出動作：處理頁面送出的資料（屬於「我的審查清單」頁面上的按鈕或表單；函式名 teacher_feedback）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /teacher/reviews/<int:submission_id>/feedback
# │ 誰能用：導師（看上面的 @role_required）
# │ 讀寫的資料表：成果送審版本（PortfolioSubmission）、教師審查意見（TeacherReviewFeedback）
# │ 主要規則在：app/services/review_service.py 的 record_teacher_feedback()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 T-08 我的審查清單｜程式（送出動作）
@review_bp.post("/teacher/reviews/<int:submission_id>/feedback")
@role_required("teacher")
def teacher_feedback(submission_id):
    submission = db.session.get(PortfolioSubmission, submission_id)
    if not submission:
        # 找不到這筆資料，顯示「找不到」（404）
        abort(404)
    try:
        record_teacher_feedback(submission, get_current_user(), request.form.get("comment"))
    except PermissionError:
        # 沒有權限就擋下來，顯示「沒有權限」（403）
        abort(403)
    except ValueError:
        # 送來的資料格式不對，顯示錯誤（400）
        abort(400)
    # 到這一行才真的存進資料庫（前面都只是準備）
    db.session.commit()
    # 處理完跳到「我的審查清單」（T-08）
    return redirect(url_for("review.teacher_reviews"))
