
# 【這個檔案有哪些功能】報告時在 Antigravity 按 Ctrl+Shift+F 搜尋編號（例如 S-06）就能找到畫面、程式、資料表三層。
#   F-18 導師班級（/staff/classes）
#   F-19 全年級學生（/staff/students）
#   F-20 學生個人資料（科辦）（/staff/students/<int:student_id>）
#   F-21 看學生上傳原檔（科辦）（/staff/documents/<int:document_id>/view）
#   F-22 轉學生（/staff/transfer-students）
#   F-23 達成率與預警（/staff/meeting）
#   F-24 點數字看名單（/staff/meeting/list）
#   F-25 科務會議匯出 Excel（/staff/meeting/export.xlsx）
#   F-26 科助權限（/staff/assistant-permissions）
#   F-27 導師權限（/staff/teacher-permissions）
#   F-31 各班證照張數（/staff/credential-classes）
#   F-32 各班證照張數匯出 Excel（/staff/credential-classes/export.xlsx）
# 每個函式上方都有「┌ … 現場要改的話」說明：先看那段，再照著改。
from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for

from app.extensions import db
from app.models import PortfolioSubmission, StudentProfile
from app.routes.main import role_required
from app.services import assistant_permissions
from app.services import once_message
from app.services.review_service import record_review_result


staff_bp = Blueprint("staff", __name__)


# ┌ 送出動作：按下「審閱」類按鈕後的處理（屬於「導師班級」頁面上的按鈕或表單；函式名 staff_review_result）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /staff/reviews/<int:submission_id>/result
# │ 誰能用：科辦教職員、系統管理員（看上面的 @role_required）
# │ 畫面檔：app/templates/staff_review_error.html
# │ 讀寫的資料表：成果送審版本（PortfolioSubmission）、專題審查結果（ProjectReviewResult）、專題修正紀錄（ProjectRevisionRecord）
# │ 主要規則在：app/services/review_service.py 的 record_review_result()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/staff_review_error.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 F-18 導師班級｜程式（送出動作）
@staff_bp.post("/staff/reviews/<int:submission_id>/result")
@role_required("staff", "admin")
def staff_review_result(submission_id):
    submission = db.session.get(PortfolioSubmission, submission_id)
    if not submission:
        from flask import abort
        # 找不到這筆資料，顯示「找不到」（404）
        abort(404)
    decision = request.form.get("decision", "")
    comment = request.form.get("comment", "").strip()
    issues = [value.strip() for value in request.form.getlist("revision_item") if value.strip()]
    if decision not in {"approved", "needs_revision", "rejected"} or (decision in {"needs_revision", "rejected"} and not comment):
        return render_template("staff_review_error.html"), 400
    from app.routes.main import get_current_user
    record_review_result(submission, get_current_user(), decision, comment, issues)
    # 到這一行才真的存進資料庫（前面都只是準備）
    db.session.commit()
    # 處理完跳到「工作台」（F-17）
    return redirect(url_for("main.staff_dashboard"))


def _chief_or_403():
    from app.routes.main import get_current_user
    from app.services import staff_roles
    user = get_current_user()
    if not staff_roles.is_chief(user):
        abort(403)  # 科助與其他行政人員不能決定誰帶哪個班
    return user


def _student_viewer_or_403():
    """全年級學生資料：科主任（含副主任），以及主任沒有關掉「查看全年級學生」的科助（2026-11-26 使用者決定）。"""
    from app.routes.main import get_current_user
    from app.services import staff_roles
    user = get_current_user()
    if staff_roles.is_chief(user):
        return user
    if staff_roles.is_assistant(user) and assistant_permissions.allowed(user, "student_view"):
        return user
    assistant_permissions.deny(user, "student_view")


# ┌ 導師班級
# │ 這是什麼：使用者打開就會看到的頁面；科主任（含副主任）決定哪位老師帶哪個班（2026-11-18 指導老師要求）；管理員頁 /admin/classes 保留作系統維護。
# │ 網址：POST /staff/classes；GET /staff/classes
# │ 誰能用：科辦教職員（看上面的 @role_required）
# │ 畫面檔：app/templates/admin_classes.html
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、導師班級關係（ClassAdvisor）、學生基本資料（StudentProfile）、使用者帳號（User）、使用者身分組（UserIdentity）
# │ 主要規則在：app/services/class_assignment_service.py 的 add()、app/services/class_assignment_service.py 的 page_data()、app/services/staff_roles.py 的 is_chief()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/admin_classes.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 F-18 導師班級｜程式
@staff_bp.get("/staff/classes")
@staff_bp.post("/staff/classes")
@role_required("staff")
def classes():
    """科主任（含副主任）決定哪位老師帶哪個班（2026-11-18 指導老師要求）；管理員頁 /admin/classes 保留作系統維護。"""
    from app.services import class_assignment_service
    user = _chief_or_403()
    error = None
    if request.method == "POST":
        try:
            advisor = class_assignment_service.add(user, request.form.get("teacher_id", type=int),
                                                   request.form.get("class_name"), request.form.get("school_year", type=int))
            # 12-28 大測試 F-10：新增成功原本沒有任何提示，要自己往下找清單
            from app.models import User
            teacher = db.session.get(User, advisor.teacher_id)
            flash(f"已指派 {teacher.display_name if teacher else '這位導師'} 負責「{advisor.class_name}」。")
            # 處理完跳到「導師班級」（F-18）
            return redirect(url_for("staff.classes"))
        except class_assignment_service.AssignmentError as exc:
            error = str(exc)
    return render_template("admin_classes.html", user=user, error=error, form_action=url_for("staff.classes"),
                           delete_endpoint="staff.class_delete", student_class_action=url_for("staff.student_class"),
                           **class_assignment_service.page_data()), (400 if error else 200)


# ┌ 送出動作：把一位還沒有班級的學生排進現有的班級（屬於「導師班級」頁面上的按鈕；函式名 student_class）
# │ 網址：POST /staff/classes/student-class
# │ 誰能用：科主任、副主任（_chief_or_403）
# │ 主要規則在：app/services/class_assignment_service.py 的 set_student_class()
# │ 現場要改的話：改提示文字 → 改下面 flash(...) 引號裡的中文；改能挑哪些班 → 改上面那個服務函式
# 功能 F-18 導師班級｜程式（送出動作）
@staff_bp.post("/staff/classes/student-class")
@role_required("staff")
def student_class():
    """12-02 使用者：用 Google 登入建立的學生沒有班級、沒有導師，科主任要能把單一學生排進某個班。"""
    from app.services import class_assignment_service
    user = _chief_or_403()
    try:
        student, teachers = class_assignment_service.set_student_class(
            user, request.form.get("student_id", type=int), request.form.get("class_name"))
    except class_assignment_service.AssignmentError as exc:
        flash(str(exc), "warning")
        return redirect(url_for("staff.classes"))
    class_name = student.student_profile.class_name
    if teachers:
        flash(f"已把 {student.display_name} 排進「{class_name}」，導師 {'、'.join(teachers)} 現在看得到他。")
    else:
        flash(f"已把 {student.display_name} 排進「{class_name}」。這個班本學年度還沒有導師，請在上面指派。", "warning")
    return redirect(url_for("staff.classes"))


# ┌ 送出動作：按下「刪除」類按鈕後的處理（屬於「導師班級」頁面上的按鈕或表單；函式名 class_delete）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /staff/classes/<int:advisor_id>/delete
# │ 誰能用：科辦教職員（看上面的 @role_required）
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、導師班級關係（ClassAdvisor）
# │ 主要規則在：app/services/class_assignment_service.py 的 remove()、app/services/staff_roles.py 的 is_chief()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 F-18 導師班級｜程式（送出動作）
@staff_bp.post("/staff/classes/<int:advisor_id>/delete")
@role_required("staff")
def class_delete(advisor_id):
    from app.routes.main import get_current_user  # noqa: F401
    from app.services import class_assignment_service
    user = _chief_or_403()
    # 12-28 大測試 F-10：移除成功、或這筆早就不在了，原本都沒有提示
    from app.models import ClassAdvisor, User
    advisor = db.session.get(ClassAdvisor, advisor_id)
    if advisor is None:
        flash("這筆指派已經不在了（可能剛剛已經移除），清單是最新的。", "warning")
        return redirect(url_for("staff.classes"))
    teacher = db.session.get(User, advisor.teacher_id)
    note = f"已移除 {teacher.display_name if teacher else '這位導師'} 的「{advisor.class_name}」指派。"
    class_assignment_service.remove(user, advisor_id)
    flash(note)
    # 處理完跳到「導師班級」（F-18）
    return redirect(url_for("staff.classes"))


# ---------- 科主任：全年級學生檢視（唯讀，2026-11-19） ----------
# ┌ 全年級學生
# │ 這是什麼：使用者打開就會看到的頁面；2026-11-30 走查 W01：每頁 30 人、需要處理的排前面；細節欄位只算這一頁（匯出 Excel 另走 meeting_export，不受分頁影響）。
# │ 網址：GET /staff/students
# │ 誰能用：科辦教職員（看上面的 @role_required）
# │ 畫面檔：app/templates/staff_students.html
# │ 讀寫的資料表：招生規則版本（AdmissionProgram）、證照成果（CredentialRecord）、課程規劃版本（CurriculumVersion）、課程與成績紀錄（LearningCourseRecord）、學習歷程產出（LearningProfileOutput）、備審審查紀錄（PackageReview）、學校獎懲紀錄（SchoolAwardRecord）、原始文件（SourceDocument）、學生基本資料（StudentProfile）、學生升學目標（StudentTarget）……
# │ 主要規則在：app/services/assistant_permissions.py 的 allowed()、app/services/chief_student_view.py 的 class_options()、app/services/chief_student_view.py 的 enrich()、app/services/chief_student_view.py 的 reconcile_scope()、app/services/chief_student_view.py 的 sort_attention_first()、app/services/chief_student_view.py 的 summaries()……
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/staff_students.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 F-19 全年級學生｜程式
@staff_bp.get("/staff/students")
@role_required("staff")
def chief_students():
    """2026-11-30 走查 W01：每頁 30 人、需要處理的排前面；細節欄位只算這一頁（匯出 Excel 另走 meeting_export，不受分頁影響）。"""
    from app.services import chief_student_view as view, paging
    user = _student_viewer_or_403()
    grade = request.args.get("grade", type=int)
    grade = grade if grade in view.GRADE_LABELS else None
    class_name = request.args.get("class_name", "").strip()
    query = request.args.get("q", "").strip()
    status = request.args.get("status", "")
    # 12-02 篩選連動：班級選單只列這個年級的班；網址帶「專五＋五資一孝」這種矛盾組合時，班級改回全部並說明
    class_options = view.class_options(include_deferred=True)
    grade, class_name, _cohort, notes = view.reconcile_scope(grade, class_name, options=class_options)
    for note in notes:
        # 畫面上方跳出的提示訊息：要改字就改引號裡的中文
        flash(note, "warning")
    # 狀態件數依「年級、班級、搜尋」目前的條件計算，點狀態只改這一項
    all_rows = view.summaries(grade, class_name, query)
    status = status if status in view.STATUS_FILTERS else ""
    counts = {key: sum(1 for row in all_rows if row["status_key"] == key) for key in view.STATUS_FILTERS}
    rows = [row for row in all_rows if row["status_key"] == status] if status else all_rows
    paged = paging.paginate(view.sort_attention_first(rows), request.args.get("page"))
    from app.services import target_preferences
    active_ids = target_preferences.current_program_ids()
    for row in paged["items"]:
        view.enrich(row, active_ids)
    params = {key: value for key, value in (("grade", grade), ("class_name", class_name), ("q", query), ("status", status)) if value}
    # 顯示畫面：app/templates/staff_students.html
    # 12-02 深度測試：沒選班級時名單不列延畢生（12-01 決定），達成率頁卻算進去（374 對 380）；寫出差了幾位
    # 12-28 大測試 L-03：只要人數，直接數，不再把延畢生的畢業狀態整個算一遍（人數與原本相同，見 tests/test_rest_fixes_perf_1228.py）
    deferred_hidden = 0 if (class_name or query) else view.deferred_count(grade)
    # 12-28：每列的「看自傳與履歷」連結只給科主任、副主任（科助看不到自傳與實習履歷，見下面 chief_student_detail 的 include_private）
    from app.services import staff_roles
    return render_template("staff_students.html", deferred_hidden=deferred_hidden, can_see_private=staff_roles.is_chief(user), user=user, rows=paged["items"], paged=paged, pager_params=params,
                           grade=grade, class_name=class_name, query=query,
                           status=status, grades=view.GRADE_LABELS, class_options=class_options, statuses=view.STATUS_FILTERS,
                           total_count=len(all_rows), match_count=len(rows), status_counts=counts)


# 全年級學生詳細頁走主任權限檢查，並留下查閱紀錄。
# ┌ 學生個人資料（科辦）
# │ 這是什麼：使用者打開就會看到的頁面
# │ 網址：GET /staff/students/<int:student_id>
# │ 誰能用：科辦教職員（看上面的 @role_required）
# │ 畫面檔：app/templates/staff_student_detail.html
# │ 讀寫的資料表：招生規則版本（AdmissionProgram）、缺曠學期合計（AttendanceSummary）、操作稽核紀錄（AuditLog）、自傳段落意見（AutobiographyComment）、自傳修改建議（AutobiographySuggestion）、證照成果（CredentialRecord）、課程規劃版本（CurriculumVersion）、課程與成績紀錄（LearningCourseRecord）、學習歷程產出（LearningProfileOutput）、備審審查紀錄（PackageReview）……
# │ 主要規則在：app/services/assistant_permissions.py 的 allowed()、app/services/audit_service.py 的 record()、app/services/chief_student_view.py 的 detail()、app/services/chief_student_view.py 的 sections_for()、app/services/deferred_graduation.py 的 can_decide()、app/services/staff_roles.py 的 is_assistant()……
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/staff_student_detail.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 F-20 學生個人資料（科辦）｜程式
@staff_bp.get("/staff/students/<int:student_id>")
@role_required("staff")
def chief_student_detail(student_id):
    from app.extensions import db
    from app.models import User
    from app.services import audit_service, chief_student_view as view
    user = _student_viewer_or_403()
    student = db.session.get(User, student_id)
    if not student:
        student = User.query.filter_by(username=str(student_id), role="student").first()
    if not student or student.role != "student" or not student.student_profile:
        # 找不到這筆資料，顯示「找不到」（404）
        abort(404)
    from app.services import staff_roles
    include_private = staff_roles.is_chief(user)  # 科助看不到自傳與實習履歷（2026-11-29 使用者決定）
    audit_service.record(user, "staff.student_view", "user", student.id,
                         {"sections": view.sections_for(include_private)}, commit=True)
    from app.services import deferred_graduation
    # 顯示畫面：app/templates/staff_student_detail.html
    return render_template("staff_student_detail.html", user=user, d=view.detail(student, include_private),
                           can_decide=deferred_graduation.can_decide(user, student))


# ---------- 延畢生：科主任、副主任代替導師確認送審（2026-11-29） ----------
# ┌ 送出動作：只限沒有班級的延畢生；科助不能代替導師確認。判斷與競態處理沿用導師的 review_snapshot_service.decide。（屬於「學生個人資料（科辦）」頁面上的按鈕或表單；函式名 deferred_decide_review）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /staff/students/<int:student_id>/package-reviews/<int:review_id>
# │ 誰能用：科辦教職員（看上面的 @role_required）
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、學習歷程產出（LearningProfileOutput）、通知（Notification）、備審審查紀錄（PackageReview）
# │ 主要規則在：app/services/deferred_graduation.py 的 can_decide()、app/services/review_snapshot_service.py 的 decide()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 F-20 學生個人資料（科辦）｜程式（送出動作）
@staff_bp.post("/staff/students/<int:student_id>/package-reviews/<int:review_id>")
@role_required("staff")
def deferred_decide_review(student_id, review_id):
    """只限沒有班級的延畢生；科助不能代替導師確認。判斷與競態處理沿用導師的 review_snapshot_service.decide。"""
    from flask import flash
    from app.models import PackageReview
    from app.routes.main import get_current_user
    from app.services import deferred_graduation, review_snapshot_service
    user = get_current_user()
    review = db.session.get(PackageReview, review_id)
    if not review or review.student_id != student_id:
        # 找不到這筆資料，顯示「找不到」（404）
        abort(404)
    if not deferred_graduation.can_decide(user, review.student):
        # 沒有權限就擋下來，顯示「沒有權限」（403）
        abort(403)
    decision = request.form.get("decision", "")
    comment = request.form.get("comment", "").strip()
    if decision not in {"confirmed", "needs_revision"}:
        # 送來的資料格式不對，顯示錯誤（400）
        abort(400, description="請選擇「確認」或「需要修改」")
    back = url_for("staff.chief_student_detail", student_id=student_id)
    if decision == "needs_revision" and not comment:
        return redirect(back + f"?comment_error={review.id}#review-{review.id}")
    from app.routes.teacher import REVIEW_COMMENT_MAX
    if len(comment) > REVIEW_COMMENT_MAX:  # 12-02 第二輪防呆（N2）：導師端限 1000 字，科主任代確認這邊沒限
        # 畫面上方跳出的提示訊息：要改字就改引號裡的中文
        flash(f"修改建議最多 {REVIEW_COMMENT_MAX} 個字，現在是 {len(comment)} 個字，請縮短後再送出。", "warning")
        return redirect(back + f"#review-{review.id}")
    try:
        review_snapshot_service.decide(review, user, decision, comment, request.form.get("taken_at", ""),
                                      autobiography_viewed=request.form.get("autobiography_viewed") == "1",
                                      reviewer_label=deferred_graduation.HANDLER_LABEL)
    except review_snapshot_service.ReviewChanged as exc:
        flash(str(exc), "warning")
        return redirect(back + "#targets")
    if decision == "confirmed":
        flash(f"已代替導師確認 {review.student.display_name} 送審的 {review.program.school_name} {review.program.department_name}，學生會收到通知。")
    else:
        flash("已送出修改建議，學生會收到通知。")
    return redirect(back + "#targets")


# ┌ 看學生上傳原檔（科辦）
# │ 這是什麼：使用者打開就會看到的頁面；科主任看學生已確認的成績單、證照原始檔。
# │ 網址：GET /staff/documents/<int:document_id>/view
# │ 誰能用：科辦教職員（看上面的 @role_required）
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、原始文件（SourceDocument）、系統設定（SystemSetting）、使用者帳號（User）
# │ 主要規則在：app/services/assistant_permissions.py 的 allowed()、app/services/audit_service.py 的 record()、app/services/file_preview.py 的 inline_file()、app/services/staff_roles.py 的 is_assistant()、app/services/staff_roles.py 的 is_chief()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 F-21 看學生上傳原檔（科辦）｜程式
@staff_bp.get("/staff/documents/<int:document_id>/view")
@role_required("staff")
def chief_document_view(document_id):
    """科主任看學生已確認的成績單、證照原始檔。"""
    from app.extensions import db
    from app.models import SourceDocument
    from app.services import audit_service
    from app.services.file_preview import inline_file
    user = _student_viewer_or_403()
    document = db.session.get(SourceDocument, document_id)
    if not document or document.status != "confirmed":
        # 找不到這筆資料，顯示「找不到」（404）
        abort(404)
    audit_service.record(user, "staff.student_document_view", "source_document", document.id,
                         {"student_id": document.owner_id}, commit=True)
    return inline_file(document.file_path, document.display_name)


# ---------- 轉學生：科主任與科辦處理（2026-11-19） ----------
# ┌ 轉學生
# │ 這是什麼：使用者打開就會看到的頁面
# │ 網址：POST /staff/transfer-students；GET /staff/transfer-students
# │ 誰能用：科辦教職員（看上面的 @role_required）
# │ 畫面檔：app/templates/staff_transfer_students.html
# │ 讀寫的資料表：學生基本資料（StudentProfile）、轉學生抵免進度紀錄（TransferCreditRecord）、使用者帳號（User）
# │ 主要規則在：app/services/chief_student_view.py 的 class_names()、app/services/transfer_student_service.py 的 rows()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/staff_transfer_students.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 F-22 轉學生｜程式
@staff_bp.get("/staff/transfer-students")
@staff_bp.post("/staff/transfer-students")
@role_required("staff")
def transfer_students():
    from app.extensions import db
    from app.routes.main import get_current_user
    from app.services import chief_student_view, transfer_student_service as service
    user = get_current_user()
    if request.method == "POST":
        # 沒有權限就擋下來，顯示「沒有權限」（403）
        abort(403)
    all_rows = service.rows()
    status = request.args.get("status", "")
    status = status if status in ("pending", "confirmed") else ""
    confirmed_count = sum(1 for row in all_rows if row["record"].teacher_confirmed)

    def waiting(row):  # 12-02 走查第 33 項：和工作台待辦同一個算法——學生已申請、還沒確認
        return not row["record"].teacher_confirmed and row["record"].status != "not_started"
    if status == "confirmed":
        rows = [row for row in all_rows if row["record"].teacher_confirmed]
    elif status == "pending":
        rows = [row for row in all_rows if waiting(row)]
    else:
        rows = all_rows
    # 顯示畫面：app/templates/staff_transfer_students.html
    return render_template("staff_transfer_students.html", user=user, rows=rows, error=None, created=None,
                           classes=chief_student_view.class_names(), status_labels=STATUS_LABELS(), status=status,
                           total_count=len(all_rows), confirmed_count=confirmed_count,
                           pending_count=sum(1 for row in all_rows if waiting(row)))



def STATUS_LABELS():
    from app.routes.transfer_credit import STATUS_LABELS as labels
    return labels


# 這個入口處理科辦端確認；正式轉科核定依教務處程序。
# ┌ 送出動作：按下「確認」類按鈕後的處理（屬於「轉學生」頁面上的按鈕或表單；函式名 transfer_confirm）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /staff/transfer-students/<int:student_id>/confirm
# │ 誰能用：科辦教職員（看上面的 @role_required）
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、系統設定（SystemSetting）、轉學生抵免進度紀錄（TransferCreditRecord）、使用者帳號（User）
# │ 主要規則在：app/services/assistant_permissions.py 的 require()、app/services/transfer_student_service.py 的 confirm()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 F-22 轉學生｜程式（送出動作）
@staff_bp.post("/staff/transfer-students/<int:student_id>/confirm")
@role_required("staff")
def transfer_confirm(student_id):
    from app.extensions import db
    from app.models import User
    from app.routes.graduation import sync_after_commit
    from app.routes.main import get_current_user
    from app.services import transfer_student_service as service
    user = get_current_user()
    assistant_permissions.require(user, "transfer_credit")
    student = db.session.get(User, student_id)
    if not student or student.role != "student":
        # 找不到這筆資料，顯示「找不到」（404）
        abort(404)
    from app.models.transfer_credit import TransferCreditRecord
    record = TransferCreditRecord.query.filter_by(student_id=student.id).first()
    if record is not None and record.status == "not_started" and request.form.get("confirmed") == "1":
        # 12-02 走查第 33 項：學生還沒申請，沒有資料可確認
        flash(f"{student.display_name} 還沒申請抵免，沒有資料可確認。")
        # 處理完跳到「轉學生」（F-22）
        return redirect(url_for("staff.transfer_students"))
    if service.confirm(user, student, request.form.get("confirmed") == "1") is None:
        abort(404)
    # 到這一行才真的存進資料庫（前面都只是準備）
    db.session.commit()
    sync_after_commit(student)
    confirmed = request.form.get("confirmed") == "1"
    # 畫面上方跳出的提示訊息：要改字就改引號裡的中文
    flash(f"已{'確認' if confirmed else '取消確認'} {student.display_name} 的抵免進度。")  # 12-01 走查：原本按了沒有任何提示
    # 處理完跳到「轉學生」（F-22）
    return redirect(url_for("staff.transfer_students"))


# ---------- 達成率與預警：科主任與科助（2026-11-24） ----------
def _meeting_viewer():
    """科主任與科助可以看；其他行政人員不行。"""
    from app.routes.main import get_current_user
    from app.services import staff_roles
    user = get_current_user()
    if not (staff_roles.is_chief(user) or staff_roles.is_assistant(user)):
        abort(403)
    return user


def _meeting_filters():
    from app.services import meeting_stats
    from app.services import chief_student_view
    group_by = request.args.get("group_by", "class")
    grade = request.args.get("grade", type=int)
    grade = grade if grade in meeting_stats.GRADE_LABELS else None
    # 12-02 篩選連動：年級 → 入學學年度 → 班級；矛盾的下一層改回全部，說明由呼叫的頁面決定要不要顯示
    grade, class_name, cohort, notes = chief_student_view.reconcile_scope(
        grade, request.args.get("class_name", "").strip(), request.args.get("cohort", type=int))
    g.meeting_filter_notes = notes
    return {"group_by": group_by if group_by in meeting_stats.GROUP_BY else "class",
            "grade": grade, "class_name": class_name, "cohort": cohort}


# ┌ 達成率與預警
# │ 這是什麼：使用者打開就會看到的頁面
# │ 網址：GET /staff/meeting
# │ 誰能用：科辦教職員（看上面的 @role_required）
# │ 畫面檔：app/templates/staff_meeting.html
# │ 讀寫的資料表：招生規則版本（AdmissionProgram）、缺曠學期合計（AttendanceSummary）、證照成果（CredentialRecord）、課程規劃版本（CurriculumVersion）、課程與成績紀錄（LearningCourseRecord）、備審審查紀錄（PackageReview）、原始文件（SourceDocument）、學生基本資料（StudentProfile）、學生升學目標（StudentTarget）、系統設定（SystemSetting）……
# │ 主要規則在：app/services/assistant_permissions.py 的 require()、app/services/chief_student_view.py 的 class_options()、app/services/chief_student_view.py 的 reconcile_scope()、app/services/journey_service.py 的 current_grade()、app/services/meeting_stats.py 的 build()、app/services/staff_roles.py 的 is_assistant()……
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/staff_meeting.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 F-23 達成率與預警｜程式
@staff_bp.get("/staff/meeting")
@role_required("staff")
def meeting_data():
    from app.services import chief_student_view, meeting_stats
    user = _meeting_viewer()
    assistant_permissions.require(user, "meeting_view")
    filters = _meeting_filters()
    for note in g.get("meeting_filter_notes", []):
        # 畫面上方跳出的提示訊息：要改字就改引號裡的中文
        flash(note, "warning")
    data = meeting_stats.build(user, **filters)
    from app.services.journey_service import current_grade
    # 12-02 篩選連動：入學學年度帶它現在是幾年級（data-p-grade），班級帶年級與學年度
    cohorts = [{"year": year, "grade": current_grade(year)}
               for year in sorted({row.admission_year for row in StudentProfile.query.all() if row.admission_year}, reverse=True)]
    # 顯示畫面：app/templates/staff_meeting.html
    return render_template("staff_meeting.html", user=user, data=data, filters=filters, group_names=meeting_stats.GROUP_BY,
                           grades=meeting_stats.GRADE_LABELS, class_options=chief_student_view.class_options(), cohorts=cohorts,
                           rules=meeting_stats.RULES)


# ┌ 點數字看名單
# │ 這是什麼：使用者打開就會看到的頁面；點數字看名單：科主任與有「查看全年級學生」權限的科助；每次查看都留下操作紀錄（只記指標與分組，不記學生內容）。
# │ 網址：GET /staff/meeting/list
# │ 誰能用：科辦教職員（看上面的 @role_required）
# │ 畫面檔：app/templates/staff_meeting_list.html
# │ 讀寫的資料表：招生規則版本（AdmissionProgram）、缺曠學期合計（AttendanceSummary）、操作稽核紀錄（AuditLog）、證照成果（CredentialRecord）、課程規劃版本（CurriculumVersion）、課程與成績紀錄（LearningCourseRecord）、備審審查紀錄（PackageReview）、原始文件（SourceDocument）、學生基本資料（StudentProfile）、學生升學目標（StudentTarget）……
# │ 主要規則在：app/services/assistant_permissions.py 的 allowed()、app/services/audit_service.py 的 record()、app/services/chief_student_view.py 的 reconcile_scope()、app/services/meeting_stats.py 的 members()、app/services/paging.py 的 paginate()、app/services/staff_roles.py 的 is_assistant()……
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/staff_meeting_list.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 F-24 點數字看名單｜程式
@staff_bp.get("/staff/meeting/list")
@role_required("staff")
def meeting_list():
    """點數字看名單：科主任與有「查看全年級學生」權限的科助；每次查看都留下操作紀錄（只記指標與分組，不記學生內容）。"""
    from app.services import audit_service, meeting_stats
    user = _student_viewer_or_403()
    filters = _meeting_filters()
    metric = request.args.get("metric", "")
    group = request.args.get("group", "").strip()
    if metric not in meeting_stats.METRICS:
        # 找不到這筆資料，顯示「找不到」（404）
        abort(404)
    from app.services import paging
    for note in g.get("meeting_filter_notes", []):
        # 畫面上方跳出的提示訊息：要改字就改引號裡的中文
        flash(note, "warning")
    rows = meeting_stats.members(user, metric, group=group, **filters)
    audit_service.record(user, "staff.meeting_list", None, None,
                         {"metric": metric, "group_by": filters["group_by"], "group": group, "count": len(rows)}, commit=True)
    # 2026-11-30 走查 W02：名單每頁 30 人，有預警原因的排前面；分頁時保留指標、分組與篩選條件
    rows = sorted(rows, key=lambda m: (0 if m["reasons"] else 1, m["student_no"] or ""))
    paged = paging.paginate(rows, request.args.get("page"))
    params = {key: value for key, value in dict(filters, metric=metric, group=group).items() if value not in (None, "")}
    # 顯示畫面：app/templates/staff_meeting_list.html
    return render_template("staff_meeting_list.html", user=user, rows=paged["items"], paged=paged, pager_params=params,
                           total=len(rows), metric=metric, metric_label=meeting_stats.METRICS[metric],
                           group=group, filters=filters, group_names=meeting_stats.GROUP_BY)


# ┌ 科務會議匯出 Excel
# │ 這是什麼：跟著主功能走的附屬網址（下載、授權回來、進度查詢或看原檔）
# │ 網址：GET /staff/meeting/export.xlsx
# │ 誰能用：科辦教職員（看上面的 @role_required）
# │ 讀寫的資料表：招生規則版本（AdmissionProgram）、缺曠學期合計（AttendanceSummary）、操作稽核紀錄（AuditLog）、證照成果（CredentialRecord）、課程規劃版本（CurriculumVersion）、課程與成績紀錄（LearningCourseRecord）、備審審查紀錄（PackageReview）、原始文件（SourceDocument）、學生基本資料（StudentProfile）、學生升學目標（StudentTarget）……
# │ 主要規則在：app/services/assistant_permissions.py 的 require()、app/services/audit_service.py 的 record()、app/services/chief_student_view.py 的 reconcile_scope()、app/services/meeting_stats.py 的 export_filename()、app/services/meeting_stats.py 的 export_xlsx()、app/services/staff_roles.py 的 is_assistant()……
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 F-25 科務會議匯出 Excel｜程式
@staff_bp.get("/staff/meeting/export.xlsx")
@role_required("staff")
def meeting_export():
    from flask import send_file
    from app.services import audit_service, meeting_stats
    user = _meeting_viewer()
    assistant_permissions.require(user, "meeting_view")
    assistant_permissions.require(user, "meeting_export")
    filters = _meeting_filters()
    scope = request.args.get("scope", "")
    scope = scope if scope in meeting_stats.EXPORT_SCOPES else None
    stream = meeting_stats.export_xlsx(user, scope=scope, **filters)
    audit_service.record(user, "staff.meeting_export", None, None,
                         {"group_by": meeting_stats.EXPORT_SCOPES[scope][1] if scope else filters["group_by"],
                          "scope": scope or "filtered"}, commit=True)
    # 把檔案傳給使用者下載或顯示；download_name= 後面是下載時的檔名
    return send_file(stream, as_attachment=True, download_name=meeting_stats.export_filename(scope),
                     mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


# ---------- 各班證照張數：科主任與科助（2026-12-28） ----------
# ┌ 各班證照張數
# │ 這是什麼：使用者打開就會看到的頁面；照科辦牆上的統計表，一列一班、一欄一種證照，每格「已拿到／目標」，可以列印
# │ 網址：GET /staff/credential-classes
# │ 誰能用：科辦教職員裡的科主任與科助（和「達成率與預警」同一條權限，主任可在科助權限關掉）
# │ 畫面檔：app/templates/staff_credential_classes.html
# │ 讀寫的資料表：證照成果（CredentialRecord）、學生基本資料（StudentProfile）、使用者（User）、系統設定（SystemSetting）；只讀不寫
# │ 主要規則在：app/services/credential_class_stats.py 的 build()、column_of()、target_count()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/staff_credential_classes.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・改證照欄位或目標成數 → 改 app/services/credential_class_stats.py 最上面的 COLUMNS
# │   ・改誰能用 → 改下面 _meeting_viewer() 與 assistant_permissions.require(...) 兩行
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 F-31 各班證照張數｜程式
@staff_bp.get("/staff/credential-classes")
@role_required("staff")
def credential_classes():
    """各班證照張數"""
    from app.services import credential_class_stats
    user = _meeting_viewer()
    assistant_permissions.require(user, "meeting_view")
    # 顯示畫面：app/templates/staff_credential_classes.html
    return render_template("staff_credential_classes.html", user=user, data=credential_class_stats.build(),
                           rules=credential_class_stats.RULES)


# ┌ 各班證照張數匯出 Excel
# │ 這是什麼：跟著主功能走的附屬網址（下載）
# │ 網址：GET /staff/credential-classes/export.xlsx
# │ 誰能用：科主任與科助；另外要有「匯出達成率與預警 Excel」權限
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、證照成果（CredentialRecord）、學生基本資料（StudentProfile）、使用者（User）
# │ 主要規則在：app/services/credential_class_stats.py 的 export_xlsx()
# 功能 F-32 各班證照張數匯出 Excel｜程式
@staff_bp.get("/staff/credential-classes/export.xlsx")
@role_required("staff")
def credential_classes_export():
    """各班證照張數匯出 Excel"""
    from flask import send_file
    from app.services import audit_service, credential_class_stats
    user = _meeting_viewer()
    assistant_permissions.require(user, "meeting_view")
    assistant_permissions.require(user, "meeting_export")
    stream = credential_class_stats.export_xlsx()
    audit_service.record(user, "staff.credential_classes_export", None, None, {}, commit=True)
    # 把檔案傳給使用者下載或顯示；download_name= 後面是下載時的檔名
    return send_file(stream, as_attachment=True, download_name=credential_class_stats.export_filename(),
                     mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


# ---------- 科助權限設定：只有科主任（含副主任）（2026-11-25） ----------
# ┌ 科助權限
# │ 這是什麼：使用者打開就會看到的頁面
# │ 網址：GET /staff/assistant-permissions
# │ 誰能用：科辦教職員（看上面的 @role_required）
# │ 畫面檔：app/templates/staff_assistant_permissions.html
# │ 讀寫的資料表：系統設定（SystemSetting）
# │ 主要規則在：app/services/assistant_permissions.py 的 settings()、app/services/staff_roles.py 的 is_chief()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/staff_assistant_permissions.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 F-26 科助權限｜程式
@staff_bp.get("/staff/assistant-permissions")
@role_required("staff")
def assistant_permission_page():
    user = _chief_or_403()
    # 顯示畫面：app/templates/staff_assistant_permissions.html
    return render_template("staff_assistant_permissions.html", user=user, permissions=assistant_permissions.PERMISSIONS,
                           state=assistant_permissions.settings(), message=once_message.take())  # 12-28 F-22：不從網址讀


# ┌ 送出動作：表單送出的核取方塊＝開啟；沒勾＝關閉。只有真的變動的項目才寫操作紀錄。（屬於「科助權限」頁面上的按鈕或表單；函式名 assistant_permission_save）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /staff/assistant-permissions
# │ 誰能用：科辦教職員（看上面的 @role_required）
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、系統設定（SystemSetting）
# │ 主要規則在：app/services/assistant_permissions.py 的 save()、app/services/staff_roles.py 的 is_chief()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 F-26 科助權限｜程式（送出動作）
@staff_bp.post("/staff/assistant-permissions")
@role_required("staff")
def assistant_permission_save():
    """表單送出的核取方塊＝開啟；沒勾＝關閉。只有真的變動的項目才寫操作紀錄。"""
    user = _chief_or_403()
    wanted = {key: request.form.get(key) == "1" for key in assistant_permissions.KEYS}
    changed = assistant_permissions.save(user, wanted)
    # 到這一行才真的存進資料庫（前面都只是準備）
    db.session.commit()
    message = f"已更新 {len(changed)} 項：{'、'.join(changed)}" if changed else "沒有變動。"
    # 處理完跳到「科助權限」（F-26）
    once_message.put(message)
    return redirect(url_for("staff.assistant_permission_page"))


# ---------- 導師權限設定：只有科主任（含副主任）（2026-11-26） ----------
# ┌ 導師權限
# │ 這是什麼：使用者打開就會看到的頁面
# │ 網址：GET /staff/teacher-permissions
# │ 誰能用：科辦教職員（看上面的 @role_required）
# │ 畫面檔：app/templates/staff_assistant_permissions.html
# │ 讀寫的資料表：系統設定（SystemSetting）
# │ 主要規則在：app/services/staff_roles.py 的 is_chief()、app/services/teacher_permissions.py 的 settings()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/staff_assistant_permissions.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 F-27 導師權限｜程式
@staff_bp.get("/staff/teacher-permissions")
@role_required("staff")
def teacher_permission_page():
    from app.services import teacher_permissions
    user = _chief_or_403()
    # 顯示畫面：app/templates/staff_assistant_permissions.html
    return render_template("staff_assistant_permissions.html", user=user, permissions=teacher_permissions.PERMISSIONS,
                           state=teacher_permissions.settings(), message=once_message.take(),
                           page_title="導師權限", save_endpoint="staff.teacher_permission_save",
                           intro="這裡只列導師原本就能做、但不一定要開放的功能，預設全部開啟。查看本班學生、確認或退回備審、段落留言是導師的核心工作，不能關。"
                                 "關掉的項目，導師的畫面會隱藏入口，後端也會直接拒絕；每次切換都會留下操作紀錄。",
                           footnote="開關套用在所有導師帳號；主任、副主任不受影響。")


# ┌ 送出動作：按下「儲存」類按鈕後的處理（屬於「導師權限」頁面上的按鈕或表單；函式名 teacher_permission_save）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /staff/teacher-permissions
# │ 誰能用：科辦教職員（看上面的 @role_required）
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、系統設定（SystemSetting）
# │ 主要規則在：app/services/staff_roles.py 的 is_chief()、app/services/teacher_permissions.py 的 save()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 F-27 導師權限｜程式（送出動作）
@staff_bp.post("/staff/teacher-permissions")
@role_required("staff")
def teacher_permission_save():
    from app.services import teacher_permissions
    user = _chief_or_403()
    wanted = {key: request.form.get(key) == "1" for key in teacher_permissions.KEYS}
    changed = teacher_permissions.save(user, wanted)
    # 到這一行才真的存進資料庫（前面都只是準備）
    db.session.commit()
    message = f"已更新 {len(changed)} 項：{'、'.join(changed)}" if changed else "沒有變動。"
    # 處理完跳到「導師權限」（F-27）
    once_message.put(message)
    return redirect(url_for("staff.teacher_permission_page"))


@staff_bp.app_context_processor
def inject_teacher_can():
    """模板用：`teacher_can('class_export')`（只管畫面，真正檢查在路由）。"""
    from app.routes.main import get_current_user
    from app.services import teacher_permissions
    return {"teacher_can": lambda key: teacher_permissions.allowed(get_current_user(), key)}


@staff_bp.app_context_processor
def inject_staff_can():
    """模板用：`staff_can('form_manage')` 判斷目前登入者能不能做這件事（只管畫面，真正檢查在路由）。"""
    from app.routes.main import get_current_user
    return {"staff_can": lambda key: assistant_permissions.allowed(get_current_user(), key)}


# ---------- 一次匯入全班缺曠（2026-12-03 使用者） ----------
# ┌ 匯入全班缺曠
# │ 這是什麼：科辦把整班的缺曠合計從 Excel 整塊複製貼上，系統先預覽、列出有問題的列，按確認才存檔。
# │ 網址：GET、POST /staff/attendance-import；範例表 GET /staff/attendance-import/template.csv
# │ 誰能用：科主任、副主任，以及主任沒有關掉「查看全年級學生」的科助（_student_viewer_or_403，和看學生缺曠同一條規則）
# │ 畫面檔：app/templates/staff_attendance_import.html
# │ 讀寫的資料表：缺曠學期合計（AttendanceSummary）、學生基本資料（StudentProfile）、使用者帳號（User）、操作稽核紀錄（AuditLog）
# │ 主要規則在：app/services/attendance_bulk.py 的 parse()、save()；假別清單在 app/services/attendance_import.py 的 LABELS
# │ 現場要改的話：
# │   ・改畫面上的字 → 打開 app/templates/staff_attendance_import.html 直接改中文
# │   ・改認得哪些欄位名稱、一次最多幾列 → 改 app/services/attendance_bulk.py
# │   ・改誰能用 → 改本函式開頭的 _student_viewer_or_403()
# 功能 F-18 匯入全班缺曠｜程式
@staff_bp.route("/staff/attendance-import", methods=["GET", "POST"])
@role_required("staff")
def attendance_import():
    from datetime import date
    from app.services import attendance_bulk, attendance_import as labels, class_assignment_service
    from app.services.journey_service import academic_year_of
    user = _student_viewer_or_403()
    page = class_assignment_service.page_data()
    context = dict(user=user, class_names=page["class_names"], class_counts=page["class_counts"],
                   labels=labels.LABELS, max_rows=attendance_bulk.MAX_ROWS,
                   form={"school_year": str(academic_year_of(date.today())), "semester": "", "class_name": "", "pasted": ""})
    if request.method == "GET":
        return render_template("staff_attendance_import.html", **context)
    form = {"school_year": request.form.get("school_year", "").strip()[:4],
            "semester": request.form.get("semester", "").strip()[:2],
            "class_name": " ".join(request.form.get("class_name", "").split())[:50],
            "pasted": request.form.get("pasted", "")[:attendance_bulk.MAX_CHARS + 1]}
    context["form"] = form
    if form["class_name"] and form["class_name"] not in page["class_counts"]:
        return render_template("staff_attendance_import.html", error="沒有這個班級，請從清單挑。", **context), 400
    try:
        good, bad = attendance_bulk.parse(form["pasted"], form["school_year"], form["semester"], form["class_name"])
    except attendance_bulk.BulkError as exc:
        return render_template("staff_attendance_import.html", error=str(exc), **context), 400
    if request.form.get("step") == "confirm":
        if not good:
            return render_template("staff_attendance_import.html", error="沒有可以存的資料。", good=good, bad=bad,
                                   **context), 400
        students, rows = attendance_bulk.save(user, good, form["class_name"])
        note = f"已存 {students} 位學生、{rows} 筆學期缺曠合計。"
        if bad:
            flash(note + f"另有 {len(bad)} 列有問題沒有存，請修正後再貼一次。", "warning")
        else:
            flash(note)
        return redirect(url_for("staff.attendance_import"))
    return render_template("staff_attendance_import.html", good=good, bad=bad, previewed=True,
                           missing=attendance_bulk.missing_students(form["class_name"], good), **context)


# 功能 F-18 匯入全班缺曠｜程式
@staff_bp.get("/staff/attendance-import/template.csv")
@role_required("staff")
def attendance_import_template():
    """範例表：標題列＋一列示範（假資料）。加上 BOM，Excel 直接開中文才不會變亂碼。"""
    from flask import Response
    from app.services import attendance_bulk
    _student_viewer_or_403()
    return Response(chr(0xFEFF) + attendance_bulk.template_text(), mimetype="text/csv; charset=utf-8",
                    headers={"Content-Disposition": "attachment; filename*=UTF-8''%E7%BC%BA%E6%9B%A0%E5%8C%AF%E5%85%A5%E7%AF%84%E4%BE%8B.csv"})
