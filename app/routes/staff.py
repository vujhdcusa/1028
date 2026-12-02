from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for

from app.extensions import db
from app.models import PortfolioSubmission, StudentProfile
from app.routes.main import role_required
from app.services import assistant_permissions
from app.services.review_service import record_review_result


staff_bp = Blueprint("staff", __name__)


@staff_bp.post("/staff/reviews/<int:submission_id>/result")
@role_required("staff", "admin")
def staff_review_result(submission_id):
    submission = db.session.get(PortfolioSubmission, submission_id)
    if not submission:
        from flask import abort
        abort(404)
    decision = request.form.get("decision", "")
    comment = request.form.get("comment", "").strip()
    issues = [value.strip() for value in request.form.getlist("revision_item") if value.strip()]
    if decision not in {"approved", "needs_revision", "rejected"} or (decision in {"needs_revision", "rejected"} and not comment):
        return render_template("staff_review_error.html"), 400
    from app.routes.main import get_current_user
    record_review_result(submission, get_current_user(), decision, comment, issues)
    db.session.commit()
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
    abort(403)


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
            class_assignment_service.add(user, request.form.get("teacher_id", type=int),
                                         request.form.get("class_name"), request.form.get("school_year", type=int))
            return redirect(url_for("staff.classes"))
        except class_assignment_service.AssignmentError as exc:
            error = str(exc)
    return render_template("admin_classes.html", user=user, error=error, form_action=url_for("staff.classes"),
                           delete_endpoint="staff.class_delete", **class_assignment_service.page_data()), (400 if error else 200)


@staff_bp.post("/staff/classes/<int:advisor_id>/delete")
@role_required("staff")
def class_delete(advisor_id):
    from app.routes.main import get_current_user  # noqa: F401
    from app.services import class_assignment_service
    user = _chief_or_403()
    class_assignment_service.remove(user, advisor_id)
    return redirect(url_for("staff.classes"))


# ---------- 科主任：全年級學生檢視（唯讀，2026-11-19） ----------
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
    # 12-02 深度測試：沒選班級時名單不列延畢生（12-01 決定），達成率頁卻算進去（374 對 380）；寫出差了幾位
    deferred_hidden = 0 if (class_name or query) else len(view.summaries(grade, view.DEFERRED_FILTER, ""))
    return render_template("staff_students.html", deferred_hidden=deferred_hidden, user=user, rows=paged["items"], paged=paged, pager_params=params,
                           grade=grade, class_name=class_name, query=query,
                           status=status, grades=view.GRADE_LABELS, class_options=class_options, statuses=view.STATUS_FILTERS,
                           total_count=len(all_rows), match_count=len(rows), status_counts=counts)


# 全年級學生詳細頁走主任權限檢查，並留下查閱紀錄。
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
        abort(404)
    from app.services import staff_roles
    include_private = staff_roles.is_chief(user)  # 科助看不到自傳與實習履歷（2026-11-29 使用者決定）
    audit_service.record(user, "staff.student_view", "user", student.id,
                         {"sections": view.sections_for(include_private)}, commit=True)
    from app.services import deferred_graduation
    return render_template("staff_student_detail.html", user=user, d=view.detail(student, include_private),
                           can_decide=deferred_graduation.can_decide(user, student))


# ---------- 延畢生：科主任、副主任代替導師確認送審（2026-11-29） ----------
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
        abort(404)
    if not deferred_graduation.can_decide(user, review.student):
        abort(403)
    decision = request.form.get("decision", "")
    comment = request.form.get("comment", "").strip()
    if decision not in {"confirmed", "needs_revision"}:
        abort(400, description="請選擇「確認」或「需要修改」")
    back = url_for("staff.chief_student_detail", student_id=student_id)
    if decision == "needs_revision" and not comment:
        return redirect(back + f"?comment_error={review.id}#review-{review.id}")
    from app.routes.teacher import REVIEW_COMMENT_MAX
    if len(comment) > REVIEW_COMMENT_MAX:  # 12-02 第二輪防呆（N2）：導師端限 1000 字，科主任代確認這邊沒限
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
        abort(404)
    audit_service.record(user, "staff.student_document_view", "source_document", document.id,
                         {"student_id": document.owner_id}, commit=True)
    return inline_file(document.file_path, document.display_name)


# ---------- 轉學生：科主任與科辦處理（2026-11-19） ----------
@staff_bp.get("/staff/transfer-students")
@staff_bp.post("/staff/transfer-students")
@role_required("staff")
def transfer_students():
    from app.extensions import db
    from app.routes.main import get_current_user
    from app.services import chief_student_view, transfer_student_service as service
    user = get_current_user()
    if request.method == "POST":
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
    return render_template("staff_transfer_students.html", user=user, rows=rows, error=None, created=None,
                           classes=chief_student_view.class_names(), status_labels=STATUS_LABELS(), status=status,
                           total_count=len(all_rows), confirmed_count=confirmed_count,
                           pending_count=sum(1 for row in all_rows if waiting(row)))



def STATUS_LABELS():
    from app.routes.transfer_credit import STATUS_LABELS as labels
    return labels


# 這個入口處理科辦端確認；正式轉科核定依教務處程序。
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
        abort(404)
    from app.models.transfer_credit import TransferCreditRecord
    record = TransferCreditRecord.query.filter_by(student_id=student.id).first()
    if record is not None and record.status == "not_started" and request.form.get("confirmed") == "1":
        # 12-02 走查第 33 項：學生還沒申請，沒有資料可確認
        flash(f"{student.display_name} 還沒申請抵免，沒有資料可確認。")
        return redirect(url_for("staff.transfer_students"))
    if service.confirm(user, student, request.form.get("confirmed") == "1") is None:
        abort(404)
    db.session.commit()
    sync_after_commit(student)
    confirmed = request.form.get("confirmed") == "1"
    flash(f"已{'確認' if confirmed else '取消確認'} {student.display_name} 的抵免進度。")  # 12-01 走查：原本按了沒有任何提示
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


@staff_bp.get("/staff/meeting")
@role_required("staff")
def meeting_data():
    from app.services import chief_student_view, meeting_stats
    user = _meeting_viewer()
    assistant_permissions.require(user, "meeting_view")
    filters = _meeting_filters()
    for note in g.get("meeting_filter_notes", []):
        flash(note, "warning")
    data = meeting_stats.build(user, **filters)
    from app.services.journey_service import current_grade
    # 12-02 篩選連動：入學學年度帶它現在是幾年級（data-p-grade），班級帶年級與學年度
    cohorts = [{"year": year, "grade": current_grade(year)}
               for year in sorted({row.admission_year for row in StudentProfile.query.all() if row.admission_year}, reverse=True)]
    return render_template("staff_meeting.html", user=user, data=data, filters=filters, group_names=meeting_stats.GROUP_BY,
                           grades=meeting_stats.GRADE_LABELS, class_options=chief_student_view.class_options(), cohorts=cohorts,
                           rules=meeting_stats.RULES)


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
        abort(404)
    from app.services import paging
    for note in g.get("meeting_filter_notes", []):
        flash(note, "warning")
    rows = meeting_stats.members(user, metric, group=group, **filters)
    audit_service.record(user, "staff.meeting_list", None, None,
                         {"metric": metric, "group_by": filters["group_by"], "group": group, "count": len(rows)}, commit=True)
    # 2026-11-30 走查 W02：名單每頁 30 人，有預警原因的排前面；分頁時保留指標、分組與篩選條件
    rows = sorted(rows, key=lambda m: (0 if m["reasons"] else 1, m["student_no"] or ""))
    paged = paging.paginate(rows, request.args.get("page"))
    params = {key: value for key, value in dict(filters, metric=metric, group=group).items() if value not in (None, "")}
    return render_template("staff_meeting_list.html", user=user, rows=paged["items"], paged=paged, pager_params=params,
                           total=len(rows), metric=metric, metric_label=meeting_stats.METRICS[metric],
                           group=group, filters=filters, group_names=meeting_stats.GROUP_BY)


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
    return send_file(stream, as_attachment=True, download_name=meeting_stats.export_filename(scope),
                     mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


# ---------- 科助權限設定：只有科主任（含副主任）（2026-11-25） ----------
@staff_bp.get("/staff/assistant-permissions")
@role_required("staff")
def assistant_permission_page():
    user = _chief_or_403()
    return render_template("staff_assistant_permissions.html", user=user, permissions=assistant_permissions.PERMISSIONS,
                           state=assistant_permissions.settings(), message=request.args.get("message"))


@staff_bp.post("/staff/assistant-permissions")
@role_required("staff")
def assistant_permission_save():
    """表單送出的核取方塊＝開啟；沒勾＝關閉。只有真的變動的項目才寫操作紀錄。"""
    user = _chief_or_403()
    wanted = {key: request.form.get(key) == "1" for key in assistant_permissions.KEYS}
    changed = assistant_permissions.save(user, wanted)
    db.session.commit()
    message = f"已更新 {len(changed)} 項：{'、'.join(changed)}" if changed else "沒有變動。"
    return redirect(url_for("staff.assistant_permission_page", message=message))


# ---------- 導師權限設定：只有科主任（含副主任）（2026-11-26） ----------
@staff_bp.get("/staff/teacher-permissions")
@role_required("staff")
def teacher_permission_page():
    from app.services import teacher_permissions
    user = _chief_or_403()
    return render_template("staff_assistant_permissions.html", user=user, permissions=teacher_permissions.PERMISSIONS,
                           state=teacher_permissions.settings(), message=request.args.get("message"),
                           page_title="導師權限", save_endpoint="staff.teacher_permission_save",
                           intro="這裡只列導師原本就能做、但不一定要開放的功能，預設全部開啟。查看本班學生、確認或退回備審、段落留言是導師的核心工作，不能關。"
                                 "關掉的項目，導師的畫面會隱藏入口，後端也會直接拒絕；每次切換都會留下操作紀錄。",
                           footnote="開關套用在所有導師帳號；主任、副主任不受影響。")


@staff_bp.post("/staff/teacher-permissions")
@role_required("staff")
def teacher_permission_save():
    from app.services import teacher_permissions
    user = _chief_or_403()
    wanted = {key: request.form.get(key) == "1" for key in teacher_permissions.KEYS}
    changed = teacher_permissions.save(user, wanted)
    db.session.commit()
    message = f"已更新 {len(changed)} 項：{'、'.join(changed)}" if changed else "沒有變動。"
    return redirect(url_for("staff.teacher_permission_page", message=message))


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
