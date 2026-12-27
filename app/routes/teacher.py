"""導師：查看本班學生資料，確認備審內容或留下修改建議。"""

# 【這個檔案有哪些功能】報告時在 Antigravity 按 Ctrl+Shift+F 搜尋編號（例如 S-06）就能找到畫面、程式、資料表三層。
#   T-09 班級總覽匯出 Excel（/teacher/class-overview.xlsx）
#   T-10 學生個人資料（導師）（/teacher/students/<int:student_id>）
#   T-11 看學生佐證檔（/teacher/evidence/<int:evidence_id>/view）
#   T-12 看學生實習履歷（/teacher/students/<int:student_id>/internship-resume）
#   T-13 看學生上傳的實習履歷（/teacher/students/<int:student_id>/internship-resume/uploads/<int:upload_id>/view）
#   T-14 學生上傳履歷的單頁圖（/teacher/students/<int:student_id>/internship-resume/uploads/<int:upload_id>/page/<int:number>）
#   T-15 學生上傳履歷直接顯示（/teacher/students/<int:student_id>/internship-resume/uploads/<int:upload_id>/inline）
#   T-16 下載學生上傳的實習履歷（/teacher/students/<int:student_id>/internship-resume/uploads/<int:upload_id>）
#   T-17 看學生上傳原檔（/teacher/documents/<int:document_id>/view）
#   T-18 審閱學生自傳（/teacher/students/<int:student_id>/autobiography/<int:output_id>/edit）
#   T-19 看學生備審 A4（/teacher/students/<int:student_id>/autobiography/<int:output_id>/portfolio）
#   T-20 從通知開學生自傳（/teacher/students/<int:student_id>/autobiography/program/<int:program_id>）
#   T-21 學生自傳版本紀錄（/teacher/students/<int:student_id>/autobiography/versions/<int:program_id>）
#   T-22 審閱學生自傳（用學號開）（/teacher/autobiography/review/<student_identifier>）
# 每個函式上方都有「┌ … 現場要改的話」說明：先看那段，再照著改。

import threading

from flask import Blueprint, abort, flash, g, jsonify, redirect, render_template, request, send_file, url_for

from app.services.teacher_names import with_title
from app.extensions import db
from app.models import (
    AdmissionProgram,
    AutobiographyComment,
    LearningProfileOutput,
    Notification,
    PackageReview,
    Portfolio,
    PortfolioEvidence,
    SourceDocument,
    StudentTarget,
    TransferCreditRecord,
    TransferPlan,
    User,
)
from app.routes.main import get_current_user, role_required
from app.services.gap_service import ALL_LABELS, analyze_gap
from app.services.journey_service import CATEGORY_KEYS, CATEGORY_LABELS, build_journey
from app.services.package_service import latest_review
from app.services import audit_service, autobiography_service, input_guard, review_snapshot_service
from app.services import autobiography_comment_service as comment_service
from app.services import transfer_plan as transfer_plan_service
from app.services.autobiography_service import latest_draft, version_of
from app.services.file_preview import inline_file
from app.services.teacher_scope import NOT_YOUR_STUDENT, advised_classes, can_view_student, students_for_teacher
from app.services.teacher_export import export_class_overview_xlsx
from app.routes import graduation as graduation_routes
from app.services import graduation_case_service, graduation_check_service
from app.services import award_source, certificate_name_check, check_dates, semester_warning
from app.models import GraduationCase, GraduationCaseEvent

teacher_bp = Blueprint("teacher", __name__)

# 12-28 大測試 T-02、T-03：導師存自傳一次只進一個；段落與整份的字數上限（數字待使用者定，先取寬鬆值）
_BIO_SAVE_LOCK = threading.Lock()
# 12-28 大測試 T-05：同一則段落註解同一瞬間送好幾次時，一次只讓一個請求「查重複再新增」
_BIO_COMMENT_LOCK = threading.Lock()
BIO_PARAGRAPH_MAX = 5000
BIO_TOTAL_MAX = 20000


# ┌ 班級總覽匯出 Excel
# │ 這是什麼：跟著主功能走的附屬網址（下載、授權回來、進度查詢或看原檔）；匯出該導師負責班級的班級總覽 Excel 檔案。可選帶 ?class_name= 篩選。
# │ 網址：GET /teacher/class-overview.xlsx
# │ 誰能用：導師（看上面的 @role_required）
# │ 讀寫的資料表：招生規則版本（AdmissionProgram）、操作稽核紀錄（AuditLog）、導師班級關係（ClassAdvisor）、證照成果（CredentialRecord）、課程規劃版本（CurriculumVersion）、課程與成績紀錄（LearningCourseRecord）、學習歷程產出（LearningProfileOutput）、備審審查紀錄（PackageReview）、學習歷程成果（Portfolio）、原始文件（SourceDocument）……
# │ 主要規則在：app/services/audit_service.py 的 record()、app/services/teacher_export.py 的 export_class_overview_xlsx()、app/services/teacher_permissions.py 的 require()、app/services/teacher_scope.py 的 advised_classes()、app/services/teacher_scope.py 的 students_for_teacher()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 T-09 班級總覽匯出 Excel｜程式
@teacher_bp.get("/teacher/class-overview.xlsx")
@role_required("teacher")
def class_overview_export():
    """匯出該導師負責班級的班級總覽 Excel 檔案。可選帶 ?class_name= 篩選。"""
    from datetime import date

    from app.services import teacher_permissions
    teacher_permissions.require(get_current_user(), "class_export")
    teacher = get_current_user()
    classes = advised_classes(teacher)
    selected_class = request.args.get("class_name", "").strip()
    if selected_class and selected_class not in classes:
        # 12-28 大測試 T-14：和學生名單頁同一個做法——不是自己的班就改成全部負責班級並提示，不再回 400 錯誤頁
        flash("剛才匯出的 Excel：找不到這個班級（或不是您帶的班），已改成匯出您帶的全部學生。", "warning")
        selected_class = ""
    students = students_for_teacher(teacher)
    if selected_class:
        students = [s for s in students if s.student_profile and s.student_profile.class_name == selected_class]

    audit_service.record(
        teacher,
        "teacher.class_overview_export",
        detail={"class_name": selected_class or "all"},
        commit=True,
    )

    xlsx_stream = export_class_overview_xlsx(students)
    # 把檔案傳給使用者下載或顯示；download_name= 後面是下載時的檔名
    return send_file(
        xlsx_stream,
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        as_attachment=True,
        # 12-28 回饋檢查 R-08：下載到的檔名用看得懂的中文（班級總覽_班級_日期.xlsx）
        download_name=f"班級總覽_{selected_class or '全部班級'}_{date.today():%Y%m%d}.xlsx",
    )


# ┌ 送出動作：處理頁面送出的資料（屬於「看學生實習履歷」頁面上的按鈕或表單；函式名 student_summary）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /teacher/students/<int:student_id>/summary
# │ 誰能用：導師（看上面的 @role_required）
# │ 畫面檔：app/templates/teacher_class_summary.html
# │ 讀寫的資料表：導師班級關係（ClassAdvisor）、證照成果（CredentialRecord）、課程與成績紀錄（LearningCourseRecord）、學習歷程成果（Portfolio）、學生基本資料（StudentProfile）、系統設定（SystemSetting）、使用者帳號（User）、使用者身分組（UserIdentity）
# │ 主要規則在：app/services/teacher_ai_summary.py 的 summarize()、app/services/teacher_permissions.py 的 require()、app/services/teacher_scope.py 的 can_view_student()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/teacher_class_summary.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 T-12 看學生實習履歷｜程式（送出動作）
@teacher_bp.post("/teacher/students/<int:student_id>/summary")
@role_required("teacher")
def student_summary(student_id):
    from app.services import teacher_permissions
    teacher_permissions.require(get_current_user(), "student_summary")
    teacher = get_current_user()
    student = db.session.get(User, student_id)
    if not student or not can_view_student(teacher, student):
        # 沒有權限就擋下來，顯示「沒有權限」（403）
        abort(403, description=NOT_YOUR_STUDENT)
    # 12-28 大測試 T-13：原本拿班級用的統計來顯示一個人，只會看到「人數：1」。改成列這位學生實際有幾筆、還缺哪一類。
    from app.models import CredentialRecord, LearningCourseRecord
    counts = {
        "成績": LearningCourseRecord.query.filter_by(student_id=student.id, confirmation_status="confirmed").count(),
        "證照": CredentialRecord.query.filter_by(student_id=student.id, confirmation_status="confirmed").count(),
        "活動經歷": Portfolio.query.filter_by(student_id=student.id, status="confirmed", deleted_at=None).count(),
    }
    missing = [label for label, number in counts.items() if not number]
    text = ("已確認的資料：" + "；".join(f"{label} {number} 筆" for label, number in counts.items()) + "。\n"
            + (f"還沒有已確認資料的類別：{'、'.join(missing)}。" if missing else "三類都已有已確認的資料。")
            + "\n只在本機統計，沒有送到外部 AI。")
    # 顯示畫面：app/templates/teacher_class_summary.html
    return render_template("teacher_class_summary.html", user=teacher, result={"mode": "local", "text": text},
                           selected=student.display_name, heading="學生資料摘要",
                           back_url=url_for("teacher.student_detail", student_id=student.id))


# 先判斷導師與學生的關係，再載入修業、插大準備與送審資料。
# ┌ 學生個人資料（導師）
# │ 這是什麼：使用者打開就會看到的頁面
# │ 網址：GET /teacher/students/<int:student_id>
# │ 誰能用：導師（看上面的 @role_required）
# │ 畫面檔：app/templates/teacher_student.html
# │ 讀寫的資料表：招生規則版本（AdmissionProgram）、自傳段落意見（AutobiographyComment）、導師班級關係（ClassAdvisor）、證照成果（CredentialRecord）、課程規劃版本（CurriculumVersion）、畢業門檻案件（GraduationCase）、畢業門檻案件歷程（GraduationCaseEvent）、課程與成績紀錄（LearningCourseRecord）、學習歷程產出（LearningProfileOutput）、備審審查紀錄（PackageReview）……
# │ 主要規則在：app/services/admission_service.py 的 published_programs()、app/services/autobiography_comment_service.py 的 open_count()、app/services/autobiography_service.py 的 latest_draft()、app/services/autobiography_service.py 的 version_of()、app/services/check_dates.py 的 countdown()、app/services/gap_service.py 的 analyze_gap()……
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/teacher_student.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 T-10 學生個人資料（導師）｜程式
@teacher_bp.get("/teacher/students/<int:student_id>")
@role_required("teacher")
def student_detail(student_id):
    teacher = get_current_user()
    student = db.session.get(User, student_id)
    if not student or not can_view_student(teacher, student):
        # 沒有權限就擋下來（403）；12-28 大測試 T-09：說明統一成「不在你帶的班級」
        abort(403, description=NOT_YOUR_STUDENT)
    journey = build_journey(student)
    record_status = request.args.get("record_status", "all")
    if record_status not in {"all", "draft", "confirmed", "other"}:
        record_status = "all"
    record_counts = {"draft": 0, "confirmed": 0, "other": 0}
    teacher_years = []
    for year in [*journey["years"], {"grade": None, "label": "尚未歸入年級", "categories": journey["unsorted"]}]:
        categories = {}
        for key in CATEGORY_KEYS:
            categories[key] = []
            for item in year["categories"][key]:
                status = item.get("confirmation_status")
                group = status if status in {"draft", "confirmed"} else "other"
                record_counts[group] += 1
                if record_status in {"all", group}:
                    categories[key].append(item)
        count = sum(len(items) for items in categories.values())
        if count:
            teacher_years.append({"grade": year["grade"], "label": year["label"], "categories": categories, "count": count})
    current_grade = journey["current_grade"] or 1
    journey_stops = [
        {
            "grade": year["grade"],
            "label": year["label"],
            "count": year["count"],
            "state": (
                "past"
                if year["grade"] < current_grade
                else "now" if year["grade"] == current_grade else "future"
            ),
        }
        for year in journey["years"]
    ]
    from app.services import target_preferences
    ranked_targets = target_preferences.display_rows(student)
    # 走查 P1-3（2026-11-25）：舊學年度簡章的目標排最後並標「舊學年度」（和學生端一致），不提醒準備
    from app.services.admission_service import published_programs
    newest = {program.id for program in published_programs()}
    programs = sorted((row.program for row, _ in ranked_targets), key=lambda program: program.id not in newest)
    preferences = {row.rule_version_id: rank for row, rank in ranked_targets}
    chosen = {program.id for program in programs}
    # 學生取消的目標：送審紀錄與快照保留，導師仍看得到（規格 10.4）
    cancelled = [r.program for r in PackageReview.query.filter_by(student_id=student.id).order_by(PackageReview.id)
                 if r.rule_version_id not in chosen]
    targets = []
    for program in programs + list(dict.fromkeys(cancelled)):
        review = latest_review(student, program)
        history = (PackageReview.query.filter_by(student_id=student.id, rule_version_id=program.id)
                   .order_by(PackageReview.requested_at.desc(), PackageReview.id.desc()).all())
        previous = review_snapshot_service.previous_confirmed(review) if review else None
        draft = latest_draft(student, program)
        gap = analyze_gap(student, program, journey)
        targets.append({
            "program": program,
            "cancelled": program.id not in chosen,
            "old": program.id not in newest,
            "preference_rank": preferences.get(program.id),
            "gap": gap,
            "reminder_suggestion": reminder_suggestion(gap),
            "submitted_autobiography": _submitted_autobiography(review, student),
            # 送審後自傳又存了新版：導師不能確認舊的那份，要請學生重新送審（組員 46531f2）
            "autobiography_changed": bool(review and review.status == "pending"
                                          and review_snapshot_service.autobiography_changed(review)),
            # 沒有自傳不能確認（P-06）：先請學生寫好自傳再送審
            "no_autobiography": bool(review and review.status == "pending" and not draft),
            "open_comments": comment_service.open_count(student, program) if draft else 0,
            "review": review,
            "history": [{"review": entry, "autobiography": _submitted_autobiography(entry, student)}
                        for entry in history if not review or entry.id != review.id],
            "previous": previous,
            "diff": (review_snapshot_service.snapshot_diff(review.snapshot_json, previous.snapshot_json)
                     if review and previous and review.id != previous.id else None),
            "autobiography": draft,
            "current_version": version_of(draft) if draft else None,
        })
    assessment = graduation_check_service.assess(student)
    grad_cases = (GraduationCase.query.filter_by(student_id=student.id)
                  .order_by(GraduationCase.id.desc()).all())
    # 顯示畫面：app/templates/teacher_student.html
    return render_template(
        "teacher_student.html",
        grad_assessment=assessment,
        grad_cases=[{"case": case, "events": case.events.order_by(GraduationCaseEvent.id.desc()).limit(5).all()}
                    for case in grad_cases],
        grad_next_check=graduation_case_service.next_check_text(assessment["stage"]),
        grad_countdown=check_dates.countdown(assessment["stage"]),
        semester_warnings=semester_warning.build(student),
        warning_labels=semester_warning.LEVEL_LABELS,
        grad_item_labels=graduation_case_service.ITEM_LABELS,
        grad_event_labels=graduation_routes.EVENT_LABELS,
        grad_result_labels=graduation_check_service.RESULT_LABELS,
        grad_disclaimer=graduation_check_service.DISCLAIMER,
        review_notices=review_snapshot_service.NOTICES,
        user=teacher,
        student=student,
        journey=journey,
        teacher_years=teacher_years,
        record_status=record_status,
        record_counts=record_counts,
        journey_stops=journey_stops,
        targets=targets,
        transfer_credit=TransferCreditRecord.query.filter_by(student_id=student.id).first(),
        transfer_plans=[{"plan": plan, "ready": transfer_plan_service.readiness(plan)}
                        for plan in TransferPlan.query.filter_by(student_id=student.id, archived=False)
                        .order_by(TransferPlan.id)],
        documents=SourceDocument.query.filter_by(owner_id=student.id, status="confirmed")
                                      .order_by(SourceDocument.created_at).all(),
        award_sources=award_source.for_student(student),
        name_check_of=lambda document: certificate_name_check.check_document(document, student),
        records_with_evidence=[r for r in Portfolio.active().filter_by(student_id=student.id).order_by(Portfolio.id).all()
                               if r.evidence_items],
        category_keys=CATEGORY_KEYS,
        category_labels=CATEGORY_LABELS,
        labels=ALL_LABELS,
        error=request.args.get("error"),
        reminded=request.args.get("reminded", type=int),
    )


def _submitted_autobiography(review, student):
    """送審快照記的那一版自傳（導師要看的是送審時的內容，不是學生之後改的）。"""
    info = (review.snapshot_json or {}).get("autobiography") if review else None
    output = db.session.get(LearningProfileOutput, info.get("output_id")) if info else None
    if not output or output.student_id != student.id or output.output_type != autobiography_service.OUTPUT_TYPE:
        return None
    return output


def gap_needs(gap):
    """缺件分析裡還沒備齊的資料類別（中文名稱，不重複）。"""
    return list(dict.fromkeys(ALL_LABELS.get(key, key) for item in gap["items"]
                              for key, level in item["levels"].items() if level < 1))


def reminder_suggestion(gap):
    """提醒內容的預設文字：列出還沒備齊的類別；導師送出前可以改。"""
    needs = gap_needs(gap)
    if needs:
        return ("請查看這個校系的備審資料，建議優先準備：" + "、".join(needs) + "。")[:180]
    return "請查看這個校系的備審要求，確認資料是否準備完整。"


# ┌ 送出動作：導師看完校系明細後，改好提醒文字送站內通知；學生點通知直接到該校系的備審頁。（屬於「看學生實習履歷」頁面上的按鈕或表單；函式名 remind_target）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /teacher/students/<int:student_id>/targets/<int:program_id>/remind
# │ 誰能用：導師（看上面的 @role_required）
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、導師班級關係（ClassAdvisor）、通知（Notification）、學生基本資料（StudentProfile）、學生升學目標（StudentTarget）、系統設定（SystemSetting）、使用者帳號（User）、使用者身分組（UserIdentity）
# │ 主要規則在：app/services/audit_service.py 的 record()、app/services/teacher_permissions.py 的 require()、app/services/teacher_scope.py 的 can_view_student()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 T-12 看學生實習履歷｜程式（送出動作）
@teacher_bp.post("/teacher/students/<int:student_id>/targets/<int:program_id>/remind")
@role_required("teacher")
def remind_target(student_id, program_id):
    """導師看完校系明細後，改好提醒文字送站內通知；學生點通知直接到該校系的備審頁。"""
    from app.services import teacher_permissions
    teacher_permissions.require(get_current_user(), "remind")
    teacher = get_current_user()
    student = _student_or_403(teacher, student_id)
    # 12-02：只能提醒志願序裡的校系（畫面上只列志願序；改網址帶收藏的校系也不送）
    if not StudentTarget.query.filter_by(student_id=student.id, rule_version_id=program_id, is_favorite=False).first():
        # 找不到這筆資料，顯示「找不到」（404）
        abort(404)
    message = (request.form.get("message") or "").strip()
    if not message or len(message) > 180:
        # 12-28 大測試 T-12：原本整頁換成錯誤頁，打的字要按上一頁才救得回來；改成留在學生頁、把字放回欄位並在上方提示
        flash(f"提醒沒有送出：提醒內容請寫 1 到 180 字（現在 {len(message)} 字），請縮短後再送一次。", "warning")
        g.teacher_form_keep = {"remind": {program_id: message}}
        return student_detail(student.id), 400
    link = url_for("student.target_gap", program_id=program_id)
    # 12-02 走查第 34 項：和工作台「提醒學生」同一條規則——同一位學生同一個校系 3 天內只提醒一次（連按兩次也不會變兩則）
    from datetime import datetime, timedelta, timezone
    from app.services import teacher_nudge
    since = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=teacher_nudge.WINDOW_DAYS)
    if Notification.query.filter(Notification.recipient_id == student.id, Notification.link == link,
                                 Notification.message.like(f"%{with_title(teacher.display_name)}提醒：%"),
                                 Notification.created_at >= since).first():
        # 畫面上方跳出的提示訊息：要改字就改引號裡的中文
        flash(f"{student.display_name} 這個校系 {teacher_nudge.WINDOW_DAYS} 天內已提醒過，不重複發送。", "warning")
        # 處理完跳到「學生個人資料（導師）」（T-10）
        return redirect(url_for("teacher.student_detail", student_id=student.id, _anchor=f"teacher-target-{program_id}"))
    note = Notification(recipient_id=student.id, message=f"{with_title(teacher.display_name)}提醒：{message}"[:255],
                        link=link)
    db.session.add(note)
    db.session.flush()
    audit_service.record(teacher, "target.teacher_reminder", "notification", note.id,
                         detail={"student_id": student.id, "program_id": program_id})
    # 到這一行才真的存進資料庫（前面都只是準備）
    db.session.commit()
    # 處理完跳到「學生個人資料（導師）」（T-10）
    return redirect(url_for("teacher.student_detail", student_id=student.id, reminded=program_id,
                            _anchor=f"teacher-target-{program_id}"))


# ┌ 送出動作：導師在「班上誰需要關心」一鍵提醒本班學生：選範本、可加一句話；同原因短時間內不重複發。（屬於「看學生實習履歷」頁面上的按鈕或表單；函式名 nudge_student）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /teacher/students/<int:student_id>/nudge
# │ 誰能用：導師（看上面的 @role_required）
# │ 讀寫的資料表：缺曠學期合計（AttendanceSummary）、操作稽核紀錄（AuditLog）、導師班級關係（ClassAdvisor）、證照成果（CredentialRecord）、課程規劃版本（CurriculumVersion）、課程與成績紀錄（LearningCourseRecord）、學習歷程產出（LearningProfileOutput）、通知（Notification）、備審審查紀錄（PackageReview）、學習歷程成果（Portfolio）……
# │ 主要規則在：app/services/teacher_nudge.py 的 send()、app/services/teacher_permissions.py 的 require()、app/services/teacher_scope.py 的 can_view_student()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 T-12 看學生實習履歷｜程式（送出動作）
@teacher_bp.post("/teacher/students/<int:student_id>/nudge")
@role_required("teacher")
def nudge_student(student_id):
    """導師在「班上誰需要關心」一鍵提醒本班學生：選範本、可加一句話；同原因短時間內不重複發。"""
    from app.services import teacher_permissions
    teacher_permissions.require(get_current_user(), "remind")
    from app.services import teacher_nudge
    teacher = get_current_user()
    student = _student_or_403(teacher, student_id)
    try:
        _, created = teacher_nudge.send(teacher, student, request.form.get("flag", ""),
                                        request.form.get("template", "default"), request.form.get("note", ""))
    except teacher_nudge.NudgeError as error:
        # 送來的資料格式不對，顯示錯誤（400）
        abort(400, description=str(error))
    # 畫面上方跳出的提示訊息：要改字就改引號裡的中文
    flash(f"已提醒 {student.display_name}，對方的首頁與通知會看到。" if created
          else f"{student.display_name} 這項原因 {teacher_nudge.WINDOW_DAYS} 天內已提醒過，不重複發送。", "message" if created else "warning")
    nxt = request.form.get("next", "")
    if not (nxt.startswith("/teacher/") and not nxt.startswith("//") and "\\" not in nxt):
        nxt = url_for("main.teacher_dashboard")
    return redirect(nxt + "#attention")


# ┌ 看學生佐證檔
# │ 這是什麼：使用者打開就會看到的頁面；導師看本班學生的佐證照片；不是自己班的學生就 403。
# │ 網址：GET /teacher/evidence/<int:evidence_id>/view
# │ 誰能用：導師（看上面的 @role_required）
# │ 讀寫的資料表：導師班級關係（ClassAdvisor）、成果佐證（PortfolioEvidence）、學生基本資料（StudentProfile）、使用者帳號（User）、使用者身分組（UserIdentity）
# │ 主要規則在：app/services/file_preview.py 的 inline_file()、app/services/teacher_scope.py 的 can_view_student()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 T-11 看學生佐證檔｜程式
@teacher_bp.get("/teacher/evidence/<int:evidence_id>/view")
@role_required("teacher")
def evidence_view(evidence_id):
    """導師看本班學生的佐證照片；不是自己班的學生就 403。"""
    evidence = db.session.get(PortfolioEvidence, evidence_id)
    if not evidence or evidence.deleted_at:
        # 找不到這筆資料，顯示「找不到」（404）
        abort(404)
    if not can_view_student(get_current_user(), evidence.portfolio.student):
        # 沒有權限就擋下來，顯示「沒有權限」（403）
        abort(403)
    return inline_file(evidence.file_path, evidence.display_name)


# ┌ 看學生實習履歷
# │ 這是什麼：使用者打開就會看到的頁面；導師唯讀查看學生的實習履歷草稿（學生按儲存或下載時存下的最新一份）。
# │ 網址：GET /teacher/students/<int:student_id>/internship-resume
# │ 誰能用：導師（看上面的 @role_required）
# │ 畫面檔：app/templates/teacher_internship_resume.html
# │ 讀寫的資料表：導師班級關係（ClassAdvisor）、證照成果（CredentialRecord）、學習歷程產出（LearningProfileOutput）、學習歷程成果（Portfolio）、學生基本資料（StudentProfile）、使用者帳號（User）、使用者身分組（UserIdentity）
# │ 主要規則在：app/services/internship_resume_draft.py 的 latest_row()、app/services/internship_resume_draft.py 的 load()、app/services/internship_resume_draft.py 的 saved_choices()、app/services/internship_uploads.py 的 list_for()、app/services/student_rules.py 的 internship_share_note()、app/services/teacher_scope.py 的 can_view_student()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/teacher_internship_resume.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 T-12 看學生實習履歷｜程式
@teacher_bp.get("/teacher/students/<int:student_id>/internship-resume")
@role_required("teacher")
def internship_resume_view(student_id):
    """導師唯讀查看學生的實習履歷草稿（學生按儲存或下載時存下的最新一份）。"""
    from app.services import internship_resume_draft as drafts
    teacher = get_current_user()
    student = db.session.get(User, student_id)
    if not student or not can_view_student(teacher, student):
        # 沒有權限就擋下來，顯示「沒有權限」（403）
        abort(403, description=NOT_YOUR_STUDENT)
    from app.services import student_rules
    share_note = student_rules.internship_share_note(student)
    if share_note:  # 11-26 使用者：專四才給導師看實習履歷
        # 顯示畫面：app/templates/teacher_internship_resume.html
        return render_template("teacher_internship_resume.html", user=teacher, student=student, share_note=share_note,
                               draft={}, saved=None, saved_at=None, drafts=drafts)
    row = drafts.latest_row(student, for_teacher=True)  # 12-01：專五以後學生自己存的版本不給導師
    from app.services import internship_uploads
    # 顯示畫面：app/templates/teacher_internship_resume.html
    return render_template("teacher_internship_resume.html", user=teacher, student=student,
                           draft=drafts.load(student, for_teacher=True), saved=drafts.saved_choices(student, for_teacher=True),
                           saved_at=row.created_at if row else None, drafts=drafts, share_note=None,
                           uploads=internship_uploads.list_for(student, for_teacher=True))


def _student_upload(student_id, upload_id):
    from app.models import LearningProfileOutput
    from app.services import internship_uploads, student_rules
    teacher = get_current_user()
    student = db.session.get(User, student_id)
    if not student or not can_view_student(teacher, student) or student_rules.internship_share_note(student):
        abort(403)
    row = db.session.get(LearningProfileOutput, upload_id)
    if (not row or row.output_type != internship_uploads.OUTPUT_TYPE or row.student_id != student.id
            or (row.content_json or {}).get("_private")):
        abort(404)
    return teacher, student, row


# ┌ 看學生上傳的實習履歷
# │ 這是什麼：使用者打開就會看到的頁面；12-01：導師在系統上看學生上傳的履歷（PDF 直接顯示、Word 轉成網頁）。
# │ 網址：GET /teacher/students/<int:student_id>/internship-resume/uploads/<int:upload_id>/view
# │ 誰能用：導師（看上面的 @role_required）
# │ 畫面檔：app/templates/internship_upload_view.html
# │ 讀寫的資料表：導師班級關係（ClassAdvisor）、學習歷程產出（LearningProfileOutput）、學生基本資料（StudentProfile）、使用者帳號（User）、使用者身分組（UserIdentity）
# │ 主要規則在：app/services/internship_uploads.py 的 page_images()、app/services/internship_uploads.py 的 preview_html()、app/services/internship_uploads.py 的 preview_state()、app/services/internship_uploads.py 的 start_pdf_preview()、app/services/student_rules.py 的 internship_share_note()、app/services/teacher_scope.py 的 can_view_student()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/internship_upload_view.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 T-13 看學生上傳的實習履歷｜程式
@teacher_bp.get("/teacher/students/<int:student_id>/internship-resume/uploads/<int:upload_id>/view")
@role_required("teacher")
def internship_resume_upload_view(student_id, upload_id):
    """12-01：導師在系統上看學生上傳的履歷（PDF 直接顯示、Word 轉成網頁）。"""
    from app.services import internship_uploads
    teacher, student, row = _student_upload(student_id, upload_id)
    if internship_uploads.preview_state(row) == "html":
        internship_uploads.start_pdf_preview(row)
    state = internship_uploads.preview_state(row)
    pages = internship_uploads.page_images(row) if state == "pdf" else 0
    # 顯示畫面：app/templates/internship_upload_view.html
    return render_template("internship_upload_view.html", user=teacher, owner=student, row=row, current_nav="工作台",
                           state=state, docx_html=internship_uploads.preview_html(row) if state != "pdf" else None, pages=pages,
                           page_url_base=url_for("teacher.internship_resume_upload_page", student_id=student.id,
                                                 upload_id=row.id, number=1)[:-1],
                           back_url=url_for("teacher.internship_resume_view", student_id=student.id),
                           back_label=f"{student.display_name} 的實習履歷",
                           download_url=url_for("teacher.internship_resume_upload_file", student_id=student.id, upload_id=row.id),
                           inline_url=url_for("teacher.internship_resume_upload_inline", student_id=student.id, upload_id=row.id))


# ┌ 學生上傳履歷的單頁圖
# │ 這是什麼：使用者打開就會看到的頁面
# │ 網址：GET /teacher/students/<int:student_id>/internship-resume/uploads/<int:upload_id>/page/<int:number>
# │ 誰能用：導師（看上面的 @role_required）
# │ 讀寫的資料表：導師班級關係（ClassAdvisor）、學習歷程產出（LearningProfileOutput）、學生基本資料（StudentProfile）、使用者帳號（User）、使用者身分組（UserIdentity）
# │ 主要規則在：app/services/internship_uploads.py 的 page_image_path()、app/services/student_rules.py 的 internship_share_note()、app/services/teacher_scope.py 的 can_view_student()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 T-14 學生上傳履歷的單頁圖｜程式
@teacher_bp.get("/teacher/students/<int:student_id>/internship-resume/uploads/<int:upload_id>/page/<int:number>")
@role_required("teacher")
def internship_resume_upload_page(student_id, upload_id, number):
    from app.services import internship_uploads
    image = internship_uploads.page_image_path(_student_upload(student_id, upload_id)[2], number)
    if not image:
        # 找不到這筆資料，顯示「找不到」（404）
        abort(404)
    # 把檔案傳給使用者下載或顯示；履歷有個資，只准這個人自己的瀏覽器暫存（private）
    response = send_file(image, mimetype="image/png", max_age=3600)
    response.cache_control.public = False
    response.cache_control.private = True
    return response


# ┌ 學生上傳履歷直接顯示
# │ 這是什麼：使用者打開就會看到的頁面
# │ 網址：GET /teacher/students/<int:student_id>/internship-resume/uploads/<int:upload_id>/inline
# │ 誰能用：導師（看上面的 @role_required）
# │ 讀寫的資料表：導師班級關係（ClassAdvisor）、學習歷程產出（LearningProfileOutput）、學生基本資料（StudentProfile）、使用者帳號（User）、使用者身分組（UserIdentity）
# │ 主要規則在：app/services/internship_uploads.py 的 inline_pdf()、app/services/student_rules.py 的 internship_share_note()、app/services/teacher_scope.py 的 can_view_student()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 T-15 學生上傳履歷直接顯示｜程式
@teacher_bp.get("/teacher/students/<int:student_id>/internship-resume/uploads/<int:upload_id>/inline")
@role_required("teacher")
def internship_resume_upload_inline(student_id, upload_id):
    from app.services import internship_uploads
    return internship_uploads.inline_pdf(_student_upload(student_id, upload_id)[2])


# ┌ 下載學生上傳的實習履歷
# │ 這是什麼：使用者打開就會看到的頁面；12-01：導師下載學生自己上傳的實習履歷版本。
# │ 網址：GET /teacher/students/<int:student_id>/internship-resume/uploads/<int:upload_id>
# │ 誰能用：導師（看上面的 @role_required）
# │ 讀寫的資料表：導師班級關係（ClassAdvisor）、學習歷程產出（LearningProfileOutput）、學生基本資料（StudentProfile）、使用者帳號（User）、使用者身分組（UserIdentity）
# │ 主要規則在：app/services/internship_uploads.py 的 path_of()、app/services/student_rules.py 的 internship_share_note()、app/services/teacher_scope.py 的 can_view_student()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 T-16 下載學生上傳的實習履歷｜程式
@teacher_bp.get("/teacher/students/<int:student_id>/internship-resume/uploads/<int:upload_id>")
@role_required("teacher")
def internship_resume_upload_file(student_id, upload_id):
    """12-01：導師下載學生自己上傳的實習履歷版本。"""
    from app.services import internship_uploads
    _, _, row = _student_upload(student_id, upload_id)
    path = internship_uploads.path_of(row)
    if not path:
        # 找不到這筆資料，顯示「找不到」（404）
        abort(404)
    content = row.content_json
    # 把檔案傳給使用者下載或顯示；download_name= 後面是下載時的檔名
    return send_file(path, as_attachment=True, download_name=content["name"],
                     mimetype=internship_uploads.MIMETYPES[content["ext"]])


# ┌ 看學生上傳原檔
# │ 這是什麼：使用者打開就會看到的頁面；導師看本班學生上傳的成績單、證照原始檔（只限學生已確認的）。
# │ 網址：GET /teacher/documents/<int:document_id>/view
# │ 誰能用：導師（看上面的 @role_required）
# │ 讀寫的資料表：導師班級關係（ClassAdvisor）、原始文件（SourceDocument）、學生基本資料（StudentProfile）、使用者帳號（User）、使用者身分組（UserIdentity）
# │ 主要規則在：app/services/file_preview.py 的 inline_file()、app/services/teacher_scope.py 的 can_view_student()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 T-17 看學生上傳原檔｜程式
@teacher_bp.get("/teacher/documents/<int:document_id>/view")
@role_required("teacher")
def document_view(document_id):
    """導師看本班學生上傳的成績單、證照原始檔（只限學生已確認的）。"""
    document = db.session.get(SourceDocument, document_id)
    if not document or document.status != "confirmed":
        # 找不到這筆資料，顯示「找不到」（404）
        abort(404)
    if not can_view_student(get_current_user(), document.owner):
        # 沒有權限就擋下來，顯示「沒有權限」（403）
        abort(403)
    return inline_file(document.file_path, document.display_name)


# ┌ 送出動作：導師看過原圖，確認姓名不一致的證照是本人的（2026-12-24 回報 F-136）
# │ 網址：POST /teacher/documents/<int:document_id>/verify-name
# │ 誰能用：導師，而且只能確認自己班的學生
# │ 主要規則在：app/services/certificate_name_check.py 的 verify_by_teacher()
# 功能 T-10 學生個人資料（導師）｜程式（送出動作）
@teacher_bp.post("/teacher/documents/<int:document_id>/verify-name")
@role_required("teacher")
def verify_document_name(document_id):
    teacher = get_current_user()
    document = db.session.get(SourceDocument, document_id)
    if not document or document.status != "confirmed":
        abort(404)
    if not can_view_student(teacher, document.owner):
        abort(403)
    count, replaced = certificate_name_check.verify_by_teacher(document, teacher)
    if count:
        is_transcript = document.document_type == "transcript"
        kind = "成績單" if is_transcript else "證照"
        link = url_for("student.learning_profile" if is_transcript else "student.learning_profile_credentials")
        db.session.add(Notification(recipient_id=document.owner_id, link=link,
                                    message=f"導師已確認你的{kind}是本人的，現在會算進準備度和畢業門檻。"))
        audit_service.record(teacher, "learning_profile.name_verify", "source_document", document.id,
                             detail={"student_id": document.owner_id, "record_count": count,
                                     **({"replaced": replaced} if replaced else {})})
        db.session.commit()
        graduation_routes.sync_after_commit(document.owner)
        flash(f"已確認這份{kind}是 {document.owner.display_name} 本人的。")
    return redirect(url_for("teacher.student_detail", student_id=document.owner_id, _anchor="student-documents"))


REVIEW_COMMENT_MAX = 1000


# 用指定送審紀錄處理導師決定，前端顯示的按鈕只提供操作入口。
# ┌ 送出動作：按下「審閱」類按鈕後的處理（屬於「班級總覽匯出 Excel」頁面上的按鈕或表單；函式名 decide_review）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /teacher/package-reviews/<int:review_id>
# │ 誰能用：導師（看上面的 @role_required）
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、導師班級關係（ClassAdvisor）、學習歷程產出（LearningProfileOutput）、通知（Notification）、備審審查紀錄（PackageReview）、學生基本資料（StudentProfile）、使用者帳號（User）、使用者身分組（UserIdentity）
# │ 主要規則在：app/services/review_snapshot_service.py 的 decide()、app/services/teacher_scope.py 的 can_view_student()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 T-09 班級總覽匯出 Excel｜程式（送出動作）
@teacher_bp.post("/teacher/package-reviews/<int:review_id>")
@role_required("teacher")
def decide_review(review_id):
    teacher, review = _reviewable_or_abort(review_id)
    decision = request.form.get("decision", "")
    comment = request.form.get("comment", "").strip()
    if decision not in {"confirmed", "needs_revision"}:
        # 送來的資料格式不對，顯示錯誤（400）
        abort(400, description="請選擇「確認」或「需要修改」")
    if len(comment) > REVIEW_COMMENT_MAX:  # 12-02 夜間走查（S1-07）：建議 10000 字照存
        # 12-28 大測試 T-12：原本整頁換成錯誤頁；改成留在學生頁、把打的字放回欄位，在上方提示要縮短
        flash(f"建議沒有送出：修改建議最多 {REVIEW_COMMENT_MAX} 個字，現在是 {len(comment)} 個字。請縮短後再送出。", "warning")
        g.teacher_form_keep = {"review": {review.id: comment}}
        return student_detail(review.student_id), 400
    # 12-02：學生已把這個校系移回收藏或刪掉時，這份送審不能再確認或退回（學生名單也不再列它）
    if not StudentTarget.query.filter_by(student_id=review.student_id, rule_version_id=review.rule_version_id,
                                         is_favorite=False).first():
        flash(f"{review.student.display_name} 已把 {review.program.school_name} {review.program.department_name} "
              "移出志願序（移回收藏或刪除），這份送審不能再確認；等學生重新排進志願序並送審再處理。", "warning")
        return redirect(url_for("teacher.student_detail", student_id=review.student_id))
    if decision == "needs_revision" and not comment:
        # 按鈕巡檢 T03：沒寫建議就留在原頁，在欄位旁提示，不要換成錯誤頁
        return redirect(url_for("teacher.student_detail", student_id=review.student_id, comment_error=review.id)
                        + f"#review-comment-{review.id}")
    try:
        review_snapshot_service.decide(review, teacher, decision, comment, request.form.get("taken_at", ""),
                                      autobiography_viewed=request.form.get("autobiography_viewed") == "1")
    except review_snapshot_service.ReviewChanged as exc:
        # 處理完跳到「學生個人資料（導師）」（T-10）
        return redirect(url_for("teacher.student_detail", student_id=review.student_id, notice=exc.code))
    if decision == "confirmed":
        # 畫面上方跳出的提示訊息：要改字就改引號裡的中文
        flash(f"已確認 {review.student.display_name} 送審的 {review.program.school_name} {review.program.department_name}，學生會收到通知。")
    else:
        flash("已送出修改建議，學生會收到通知。")
    # 處理完跳到「學生個人資料（導師）」（T-10）
    return redirect(url_for("teacher.student_detail", student_id=review.student_id))


def _reviewable_or_abort(review_id):
    teacher = get_current_user()
    review = db.session.get(PackageReview, review_id)
    if not review:
        abort(404)
    if not can_view_student(teacher, review.student):
        abort(403, description=NOT_YOUR_STUDENT)
    return teacher, review


# ┌ 送出動作：導師按錯時撤回確認；要寫原因，原本的確認紀錄保留。（屬於「班級總覽匯出 Excel」頁面上的按鈕或表單；函式名 withdraw_review）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /teacher/package-reviews/<int:review_id>/withdraw
# │ 誰能用：導師（看上面的 @role_required）
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、導師班級關係（ClassAdvisor）、備審審查紀錄（PackageReview）、學生基本資料（StudentProfile）、使用者帳號（User）、使用者身分組（UserIdentity）
# │ 主要規則在：app/services/review_snapshot_service.py 的 withdraw()、app/services/teacher_scope.py 的 can_view_student()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 T-09 班級總覽匯出 Excel｜程式（送出動作）
@teacher_bp.post("/teacher/package-reviews/<int:review_id>/withdraw")
@role_required("teacher")
def withdraw_review(review_id):
    """導師按錯時撤回確認；要寫原因，原本的確認紀錄保留。"""
    teacher, review = _reviewable_or_abort(review_id)
    was_revision = review.status == "needs_revision"
    try:
        review_snapshot_service.withdraw(review, teacher, request.form.get("reason", "").strip())
    except ValueError as exc:
        # 送來的資料格式不對，顯示錯誤（400）
        abort(400, description=str(exc))
    if was_revision:  # 12-28 大測試 T-11：收回「請學生修改」
        flash("已收回修改建議，學生會收到通知。原本的建議還在欄位裡，改好後請重新送出。")
    # 處理完跳到「學生個人資料（導師）」（T-10）
    return redirect(url_for("teacher.student_detail", student_id=review.student_id))


# ┌ 審閱學生自傳
# │ 這是什麼：使用者打開就會看到的頁面；導師直接修改學生自傳、留段落意見；每次儲存都是新的一版，學生看得到改了哪裡。
# │ 網址：POST /teacher/students/<int:student_id>/autobiography/<int:output_id>/edit；GET /teacher/students/<int:student_id>/autobiography/<int:output_id>/edit
# │ 誰能用：導師（看上面的 @role_required）
# │ 畫面檔：app/templates/teacher_autobiography_edit.html
# │ 讀寫的資料表：招生規則版本（AdmissionProgram）、操作稽核紀錄（AuditLog）、自傳段落意見（AutobiographyComment）、自傳修改建議（AutobiographySuggestion）、導師班級關係（ClassAdvisor）、學習歷程產出（LearningProfileOutput）、通知（Notification）、備審審查紀錄（PackageReview）、學生基本資料（StudentProfile）、使用者帳號（User）……
# │ 主要規則在：app/services/audit_service.py 的 record()、app/services/autobiography_comment_service.py 的 threads()、app/services/autobiography_service.py 的 latest_draft()、app/services/autobiography_service.py 的 save_edits()、app/services/autobiography_service.py 的 version_of()、app/services/autobiography_suggestion_service.py 的 for_paragraphs()……
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/teacher_autobiography_edit.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 T-18 審閱學生自傳｜程式
@teacher_bp.get("/teacher/students/<int:student_id>/autobiography/<int:output_id>/edit")
@teacher_bp.post("/teacher/students/<int:student_id>/autobiography/<int:output_id>/edit")
@role_required("teacher")
def autobiography_edit(student_id, output_id):
    """導師直接修改學生自傳、留段落意見；每次儲存都是新的一版，學生看得到改了哪裡。"""
    teacher = get_current_user()
    student = db.session.get(User, student_id)
    if not student or not can_view_student(teacher, student):
        # 沒有權限就擋下來，顯示「沒有權限」（403）
        abort(403, description=NOT_YOUR_STUDENT)
    output = db.session.get(LearningProfileOutput, output_id)
    if not output or output.output_type != autobiography_service.OUTPUT_TYPE or output.student_id != student.id:
        # 找不到這筆資料，顯示「找不到」（404）
        abort(404)
    program = db.session.get(AdmissionProgram, output.content_json.get("program_id"))
    if request.method == "POST":
        count = len(output.content_json.get("paragraphs", []))
        # 12-28 大測試 T-04：表單少帶某幾段的欄位（頁面壞掉或舊表單）時，那幾段沿用原文，不要當成清空
        kept = output.content_json.get("paragraphs", [])
        texts = [request.form.get(f"paragraph_{i}", kept[i].get("text") or "") for i in range(count)]
        # 11-18 起段落意見改用下方的段落註解；舊表單（有 comment_ 欄位）仍照舊存進段落意見
        comments = ([request.form.get(f"comment_{i}", "") for i in range(count)]
                    if any(f"comment_{i}" in request.form for i in range(count)) else None)
        if count and not any(text.strip() for text in texts):
            # 12-02 使用者：導師把每一段都清空也能存成新的一版並通知學生；擋下並說明（原本的內容不動）
            flash("每一段都是空白，沒有儲存。要刪掉某一段請只清那一段；整份重寫請先保留至少一段文字。", "warning")
            return redirect(url_for("teacher.autobiography_edit", student_id=student.id, output_id=output.id))
        originals = output.content_json.get("paragraphs", [])
        # 12-28 大測試 T-03：段落內文原本沒有字數上限（一段貼 20 萬字也存得進去）。
        # 學生原本就超過的段落，導師沒改它就不擋，免得導師連別段都存不了。
        too_long = [i + 1 for i, text in enumerate(texts)
                    if len(text.strip()) > BIO_PARAGRAPH_MAX and text.strip() != (originals[i].get("text") or "").strip()]
        total = sum(len(text.strip()) for text in texts)
        if too_long or (total > BIO_TOTAL_MAX and total > sum(len((p.get("text") or "").strip()) for p in originals)):
            where = f"第 {'、'.join(str(n) for n in too_long)} 段超過上限" if too_long else f"整份共 {total} 字，超過上限"
            flash(f"沒有儲存：{where}。每一段最多 {BIO_PARAGRAPH_MAX} 字、整份最多 {BIO_TOTAL_MAX} 字，請刪減後再存。", "warning")
            return redirect(url_for("teacher.autobiography_edit", student_id=student.id, output_id=output.id))
        # 12-28 大測試 T-01：一個字都沒改也會多出一版並通知學生；內容沒變就不存、不通知
        same_text = all(text.strip() == (p.get("text") or "").strip() for text, p in zip(texts, originals))
        same_comment = comments is None or all(
            comment.strip()[:500] == (p.get("teacher_comment") or "") for comment, p in zip(comments, originals))
        if count and same_text and same_comment:
            flash("內容沒有變動，沒有存新版。", "info")
            return redirect(url_for("teacher.autobiography_edit", student_id=student.id, output_id=output.id))
        try:
            # 12-28 大測試 T-02：同一份表單同時送好幾次，會各存一版而且版號相同。
            # 一次只讓一個導師存檔進去；排到的人先結束手上的交易再查最新版，查到別人剛存的就走下面「已有新版本」。
            # 只擋得住同一個程序裡的請求（展示站是單一程序）；學生端存檔不經過這裡。
            with _BIO_SAVE_LOCK:
                db.session.rollback()
                output = db.session.get(LearningProfileOutput, output_id)
                saved = autobiography_service.save_edits(output, texts, teacher, comments=comments)
            db.session.add(Notification(
                recipient_id=student.id,
                message=f"{with_title(teacher.display_name)}修改了你的自傳，請查看改了哪裡。"[:255],
                link=url_for("student.autobiography_versions", program_id=program.id, v=saved.id),
            ))
            audit_service.record(teacher, "autobiography.teacher_edit", "learning_profile_output", saved.id,
                                 detail={"student_id": student.id}, commit=True)
        except autobiography_service.StaleVersion as exc:
            latest = latest_draft(student, program)
            return _render_edit(teacher, student, program, latest,
                                stale={"message": str(exc), "texts": texts, "comments": comments or [""] * count,
                                       "paragraphs": output.content_json["paragraphs"]}), 409
        # 處理完跳到「學生個人資料（導師）」（T-10）
        return redirect(url_for("teacher.student_detail", student_id=student.id, saved=1))
    return _render_edit(teacher, student, program, output)


# ┌ 看學生備審 A4
# │ 這是什麼：使用者打開就會看到的頁面
# │ 網址：POST /teacher/students/<int:student_id>/autobiography/<int:output_id>/portfolio；GET /teacher/students/<int:student_id>/autobiography/<int:output_id>/portfolio
# │ 誰能用：導師（看上面的 @role_required）
# │ 畫面檔：app/templates/teacher_portfolio_preview.html
# │ 讀寫的資料表：招生規則版本（AdmissionProgram）、自傳段落意見（AutobiographyComment）、導師班級關係（ClassAdvisor）、證照成果（CredentialRecord）、課程與成績紀錄（LearningCourseRecord）、學習歷程產出（LearningProfileOutput）、通知（Notification）、學習歷程成果（Portfolio）、學生基本資料（StudentProfile）、使用者帳號（User）……
# │ 主要規則在：app/services/autobiography_comment_service.py 的 add_portfolio_feedback()、app/services/autobiography_comment_service.py 的 threads()、app/services/autobiography_service.py 的 version_of()、app/services/portfolio_view.py 的 build()、app/services/teacher_scope.py 的 can_view_student()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/teacher_portfolio_preview.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 T-19 看學生備審 A4｜程式
@teacher_bp.get("/teacher/students/<int:student_id>/autobiography/<int:output_id>/portfolio")
@teacher_bp.post("/teacher/students/<int:student_id>/autobiography/<int:output_id>/portfolio")
@role_required("teacher")
def portfolio_preview(student_id, output_id):
    from app.services import portfolio_view

    teacher = get_current_user()
    student = _student_or_403(teacher, student_id)
    output = db.session.get(LearningProfileOutput, output_id)
    if not output or output.student_id != student.id or output.output_type != autobiography_service.OUTPUT_TYPE:
        # 找不到這筆資料，顯示「找不到」（404）
        abort(404)
    program = db.session.get(AdmissionProgram, output.content_json.get("program_id"))
    if not program:
        abort(404)
    data = portfolio_view.build(student, program, draft=output)
    if request.method == "POST":
        pages = {11: ("封面", "pv-cover"), 12: ("目錄", "pv-toc-title")}
        pages.update({
            (1 if chapter["code"] == "resume" else int(chapter["code"])): (
                chapter["title"],
                "chapter-resume" if chapter["code"] in {"01", "resume"} else f"chapter-{chapter['code']}",
            )
            for chapter in data["toc"]
        })
        for index, year in enumerate(data["years"], start=1):
            pages[20 + index] = (f"{year['label']}學習歷程", f"year-03-{index}")
        for chapter_code, paragraphs in (("04", data["bio"]), ("05", data["plan"])):
            for paragraph in paragraphs:
                index = paragraph["index"]
                pages[100 + index] = (
                    f"{'自傳' if chapter_code == '04' else '讀書計畫'}第 {index + 1} 段起",
                    f"advice-writing-{index}",
                )
        page_key = request.form.get("page_key", type=int)
        if page_key not in pages:
            # 送來的資料格式不對，顯示錯誤（400）
            abort(400)
        title, anchor = pages[page_key]
        try:
            comment_service.add_portfolio_feedback(teacher, student, output, page_key, title, anchor,
                                                   request.form.get("text"))
        except comment_service.CommentError as exc:
            abort(400, description=str(exc))
        # 處理完跳到「看學生備審 A4」（T-19）
        return redirect(url_for("teacher.portfolio_preview", student_id=student.id,
                                output_id=output.id, _anchor=anchor))
    paragraphs = output.content_json.get("paragraphs", [])
    threads, orphans = comment_service.threads(student, program, paragraphs)
    # 顯示畫面：app/templates/teacher_portfolio_preview.html
    return render_template("teacher_portfolio_preview.html", user=teacher, student=student,
                           program=program, output=output, version=version_of(output),
                           threads=threads, orphan_threads=orphans, paragraph_count=len(paragraphs),
                           data=data)


def _render_edit(teacher, student, program, output, stale=None, comment_error=None):
    from app.services import autobiography_suggestion_service as suggestions
    paragraphs = output.content_json.get("paragraphs", [])
    by_paragraph, orphans = comment_service.threads(student, program, paragraphs)
    latest = latest_draft(student, program)
    pending_suggestions = suggestions.pending(student, program.id) if program else []
    suggestions_by_paragraph = suggestions.for_paragraphs(student, program.id, len(paragraphs)) if program else [[] for _ in paragraphs]

    all_students = students_for_teacher(teacher)
    queue = []
    current_idx = None
    for s in all_students:
        s_draft = latest_draft(s, program) if program else None
        s_review = latest_review(s, program) if program else None
        # 只列有自傳可看的學生：送審時沒有自傳的人點進去會是 404
        if s_draft or s.id == student.id:
            s_pending = suggestions.pending(s, program.id) if program else []
            is_cur = (s.id == student.id)
            if is_cur:
                current_idx = len(queue)
            queue.append({
                "student": s,
                "draft": s_draft,
                "review": s_review,
                "version": version_of(s_draft) if s_draft else ((s_review.snapshot_json or {}).get("autobiography") or {}).get("version"),
                "pending_count": len(s_pending),
                "is_current": is_cur,
            })

    prev_student = queue[current_idx - 1]["student"] if current_idx is not None and current_idx > 0 else None
    next_student = queue[current_idx + 1]["student"] if current_idx is not None and current_idx < len(queue) - 1 else None

    review = latest_review(student, program) if program else None
    mode = request.args.get("mode", "suggest")
    if mode not in {"view", "suggest", "edit"}:
        mode = "suggest"

    return render_template("teacher_autobiography_edit.html", user=teacher, student=student, program=program,
                           output=output, version=version_of(output), stale=stale,
                           threads=by_paragraph, orphan_threads=orphans, comment_error=comment_error,
                           is_latest=bool(latest and latest.id == output.id),
                           pending_suggestions=pending_suggestions,
                           suggestions_by_paragraph=suggestions_by_paragraph,
                           queue=queue, prev_student=prev_student, next_student=next_student,
                           review=review, mode=mode)


def _student_or_403(teacher, student_id):
    student = db.session.get(User, student_id)
    if not student or not can_view_student(teacher, student):
        abort(403, description=NOT_YOUR_STUDENT)  # 12-28 大測試 T-09
    return student


# ┌ 送出動作：導師在學生自傳選取一句話，提出建議修改（學生決定接受或不接受）；只限自己班的學生、最新一版。（屬於「審閱學生自傳」頁面上的按鈕或表單；函式名 autobiography_suggest）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /teacher/students/<int:student_id>/autobiography/<int:output_id>/suggestions
# │ 誰能用：導師（看上面的 @role_required）
# │ 讀寫的資料表：招生規則版本（AdmissionProgram）、操作稽核紀錄（AuditLog）、自傳修改建議（AutobiographySuggestion）、導師班級關係（ClassAdvisor）、學習歷程產出（LearningProfileOutput）、通知（Notification）、學生基本資料（StudentProfile）、使用者帳號（User）、使用者身分組（UserIdentity）
# │ 主要規則在：app/services/autobiography_service.py 的 latest_draft()、app/services/autobiography_suggestion_service.py 的 add()、app/services/teacher_scope.py 的 can_view_student()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 T-18 審閱學生自傳｜程式（送出動作）
@teacher_bp.post("/teacher/students/<int:student_id>/autobiography/<int:output_id>/suggestions")
@role_required("teacher")
def autobiography_suggest(student_id, output_id):
    """導師在學生自傳選取一句話，提出建議修改（學生決定接受或不接受）；只限自己班的學生、最新一版。"""
    from app.services import autobiography_suggestion_service as suggestions
    teacher = get_current_user()
    student = _student_or_403(teacher, student_id)
    output = db.session.get(LearningProfileOutput, output_id)
    if not output or output.student_id != student.id or output.output_type != autobiography_service.OUTPUT_TYPE:
        # 找不到這筆資料，顯示「找不到」（404）
        abort(404)
    program = db.session.get(AdmissionProgram, output.content_json.get("program_id"))
    latest = latest_draft(student, program) if program else None
    if not latest or latest.id != output.id:
        # 中斷並顯示錯誤代碼 409
        abort(409, description="這不是最新的一版，請重新整理後再提出建議。")
    # 12-28 大測試 T-06：同一段文字已經有還沒回覆的建議，就不再收一則（重複的不重存、範圍重疊的請導師等學生回覆）
    paragraph = request.form.get("paragraph", type=int)
    start, end = request.form.get("start", type=int), request.form.get("end", type=int)
    if paragraph is not None and start is not None and end is not None:
        for old in suggestions.pending(student, program.id):
            if old.output_id == output.id and old.paragraph == paragraph and start < old.end and end > old.start:
                same = (old.start, old.end, old.replacement) == (start, end, (request.form.get("replacement") or "").strip())
                flash("這則建議已經送出過，不用再送一次。" if same
                      else "這段文字已有一則待回覆的建議，等學生回覆後再提新的。", "warning")
                return redirect(url_for("teacher.autobiography_edit", student_id=student.id, output_id=output.id,
                                        _anchor=f"paragraph-{paragraph}"))
    try:
        suggestions.add(teacher, student, output, request.form.get("paragraph", type=int),
                        request.form.get("start", type=int), request.form.get("end", type=int),
                        request.form.get("replacement"))
    except suggestions.SuggestionError as exc:
        # 送來的資料格式不對，顯示錯誤（400）
        abort(400, description=str(exc))
    # 處理完跳到「審閱學生自傳」（T-18）
    return redirect(url_for("teacher.autobiography_edit", student_id=student.id, output_id=output.id,
                            _anchor=f"paragraph-{request.form.get('paragraph', type=int)}"))


# ┌ 送出動作：導師在學生自傳選取文字後呼叫小助手幫我改。（屬於「審閱學生自傳」頁面上的按鈕或表單；函式名 autobiography_teacher_assistant_rewrite）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /teacher/students/<int:student_id>/autobiography/<int:output_id>/assistant-rewrite
# │ 誰能用：導師（看上面的 @role_required）
# │ 讀寫的資料表：招生規則版本（AdmissionProgram）、操作稽核紀錄（AuditLog）、自傳修改建議（AutobiographySuggestion）、導師班級關係（ClassAdvisor）、學習歷程產出（LearningProfileOutput）、學生基本資料（StudentProfile）、系統設定（SystemSetting）、使用者帳號（User）、使用者身分組（UserIdentity）
# │ 主要規則在：app/services/autobiography_assistant_service.py 的 rewrite_selection()、app/services/autobiography_service.py 的 latest_draft()、app/services/input_guard.py 的 posted_mapping()、app/services/teacher_permissions.py 的 require()、app/services/teacher_scope.py 的 can_view_student()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 T-18 審閱學生自傳｜程式（送出動作）
@teacher_bp.post("/teacher/students/<int:student_id>/autobiography/<int:output_id>/assistant-rewrite")
@role_required("teacher")
def autobiography_teacher_assistant_rewrite(student_id, output_id):
    """導師在學生自傳選取文字後呼叫小助手幫我改。"""
    from app.services import teacher_permissions
    teacher_permissions.require(get_current_user(), "bio_ai")
    teacher = get_current_user()
    student = _student_or_403(teacher, student_id)
    output = db.session.get(LearningProfileOutput, output_id)
    if not output or output.student_id != student.id or output.output_type != autobiography_service.OUTPUT_TYPE:
        # 找不到這筆資料，顯示「找不到」（404）
        abort(404)
    program = db.session.get(AdmissionProgram, output.content_json.get("program_id"))
    latest = latest_draft(student, program) if program else None
    if not latest or latest.id != output.id:
        # 中斷並顯示錯誤代碼 409
        abort(409, description="這不是最新的一版，請重新整理後再提出建議。")

    data = input_guard.posted_mapping(request)
    try:
        paragraph = int(data.get("paragraph"))
        start = int(data.get("start"))
        end = int(data.get("end"))
    except (ValueError, TypeError):
        # 送來的資料格式不對，顯示錯誤（400）
        abort(400, description="選取範圍無效。")

    from app.services import autobiography_assistant_service
    wants_json = request.is_json or request.headers.get("X-Requested-With") == "XMLHttpRequest"
    try:
        suggestion = autobiography_assistant_service.rewrite_selection(
            actor=teacher,
            student=student,
            output=output,
            paragraph=paragraph,
            start=start,
            end=end
        )
    except autobiography_assistant_service.SuggestionError as exc:
        # 防造假與缺曠攔截的原因要讓導師看到（頁面用 JSON 讀錯誤訊息）
        if wants_json:
            return jsonify(ok=False, error=str(exc)), 400
        abort(400, description=str(exc))

    if wants_json:
        # 回傳資料給網頁上的 JavaScript（不是整頁畫面）
        return jsonify(
            ok=True,
            suggestion_id=suggestion.id,
            original=suggestion.original,
            replacement=suggestion.replacement,
            paragraph=suggestion.paragraph,
            start=suggestion.start,
            end=suggestion.end
        )
    # 畫面上方跳出的提示訊息：要改字就改引號裡的中文
    flash("小助手已為學生建立建議修改。")
    # 處理完跳到「審閱學生自傳」（T-18）
    return redirect(url_for("teacher.autobiography_edit", student_id=student.id, output_id=output.id,
                            _anchor=f"paragraph-{paragraph}"))


# ┌ 從通知開學生自傳
# │ 這是什麼：跟著主功能走的附屬網址（下載、授權回來、進度查詢或看原檔）；通知連結用：一律打開這個校系最新一版的自傳（通知寄出後學生可能又存了新版）。
# │ 網址：GET /teacher/students/<int:student_id>/autobiography/program/<int:program_id>
# │ 誰能用：導師（看上面的 @role_required）
# │ 讀寫的資料表：招生規則版本（AdmissionProgram）、導師班級關係（ClassAdvisor）、學習歷程產出（LearningProfileOutput）、學生基本資料（StudentProfile）、使用者帳號（User）、使用者身分組（UserIdentity）
# │ 主要規則在：app/services/autobiography_service.py 的 latest_draft()、app/services/teacher_scope.py 的 can_view_student()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 T-20 從通知開學生自傳｜程式
@teacher_bp.get("/teacher/students/<int:student_id>/autobiography/program/<int:program_id>")
@role_required("teacher")
def autobiography_latest(student_id, program_id):
    """通知連結用：一律打開這個校系最新一版的自傳（通知寄出後學生可能又存了新版）。"""
    student = _student_or_403(get_current_user(), student_id)
    program = db.session.get(AdmissionProgram, program_id)
    draft = latest_draft(student, program) if program else None
    if not draft:
        # 找不到這筆資料，顯示「找不到」（404）
        abort(404)
    # 處理完跳到「審閱學生自傳」（T-18）
    return redirect(url_for("teacher.autobiography_edit", student_id=student.id, output_id=draft.id))


# ┌ 學生自傳版本紀錄
# │ 這是什麼：使用者打開就會看到的頁面；導師看學生自傳的所有版本與差異（組員 0837903）；只限自己班的學生。
# │ 網址：GET /teacher/students/<int:student_id>/autobiography/versions/<int:program_id>
# │ 誰能用：導師（看上面的 @role_required）
# │ 畫面檔：app/templates/autobiography_versions.html
# │ 讀寫的資料表：招生規則版本（AdmissionProgram）、導師班級關係（ClassAdvisor）、學習歷程產出（LearningProfileOutput）、學生基本資料（StudentProfile）、使用者帳號（User）、使用者身分組（UserIdentity）
# │ 主要規則在：app/services/autobiography_service.py 的 versions()、app/services/teacher_scope.py 的 can_view_student()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/autobiography_versions.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 T-21 學生自傳版本紀錄｜程式
@teacher_bp.get("/teacher/students/<int:student_id>/autobiography/versions/<int:program_id>")
@role_required("teacher")
def autobiography_versions(student_id, program_id):
    """導師看學生自傳的所有版本與差異（組員 0837903）；只限自己班的學生。"""
    from app.routes.student import _version_view
    teacher = get_current_user()
    student = _student_or_403(teacher, student_id)
    program = db.session.get(AdmissionProgram, program_id)
    if not program or not autobiography_service.versions(student, program):
        # 找不到這筆資料，顯示「找不到」（404）
        abort(404)
    # 顯示畫面：app/templates/autobiography_versions.html
    return render_template("autobiography_versions.html", user=teacher, student=student, program=program,
                           teacher_view=True, cancelled=False,
                           **_version_view(student, program, request.args.get("v", type=int)))


# ┌ 送出動作：導師在某一段新增註解；同一段可以有很多則。（屬於「審閱學生自傳」頁面上的按鈕或表單；函式名 autobiography_comment）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /teacher/students/<int:student_id>/autobiography/<int:output_id>/comments
# │ 誰能用：導師（看上面的 @role_required）
# │ 畫面檔：app/templates/teacher_autobiography_edit.html
# │ 讀寫的資料表：招生規則版本（AdmissionProgram）、操作稽核紀錄（AuditLog）、自傳段落意見（AutobiographyComment）、自傳修改建議（AutobiographySuggestion）、導師班級關係（ClassAdvisor）、學習歷程產出（LearningProfileOutput）、通知（Notification）、備審審查紀錄（PackageReview）、學生基本資料（StudentProfile）、使用者帳號（User）……
# │ 主要規則在：app/services/autobiography_comment_service.py 的 add_comment()、app/services/autobiography_comment_service.py 的 threads()、app/services/autobiography_service.py 的 latest_draft()、app/services/autobiography_service.py 的 version_of()、app/services/autobiography_suggestion_service.py 的 for_paragraphs()、app/services/autobiography_suggestion_service.py 的 pending()……
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/teacher_autobiography_edit.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 T-18 審閱學生自傳｜程式（送出動作）
@teacher_bp.post("/teacher/students/<int:student_id>/autobiography/<int:output_id>/comments")
@role_required("teacher")
def autobiography_comment(student_id, output_id):
    """導師在某一段新增註解；同一段可以有很多則。"""
    teacher = get_current_user()
    student = _student_or_403(teacher, student_id)
    output = db.session.get(LearningProfileOutput, output_id)
    if not output or output.output_type != autobiography_service.OUTPUT_TYPE or output.student_id != student.id:
        # 找不到這筆資料，顯示「找不到」（404）
        abort(404)
    paragraph = request.form.get("paragraph", type=int)
    try:
        # 12-03：同一段的註解框在頁面上有兩份、掛同一個表單，送來可能是兩個 text（一個空的）；取有填字的那一個
        text = next((value for value in request.form.getlist("text") if value.strip()), "")
        # 12-28 大測試 T-05：連點或重送會留下好幾則一模一樣的註解（註解不能刪）。
        # 同一位導師在同一段已有一則同樣文字、還沒處理的註解，就不再新增、不再通知。
        # 「先查再寫」中間沒有鎖時，同一瞬間送 4 次還是會存 4 則；所以整段包進一把鎖，
        # 排到的人先結束手上的交易再查，才看得到前一個人剛存的那一則（做法同 T-02 的存檔鎖）。
        # 只擋得住同一個程序裡的請求（展示站是單一程序）。
        program_id = output.content_json.get("program_id")
        with _BIO_COMMENT_LOCK:
            db.session.rollback()
            teacher = get_current_user()
            student = db.session.get(User, student_id)
            output = db.session.get(LearningProfileOutput, output_id)
            duplicate = paragraph is not None and text.strip() and AutobiographyComment.query.filter_by(
                student_id=student.id, program_id=program_id, paragraph=paragraph,
                author_id=teacher.id, parent_id=None, resolved_at=None, text=text.strip()).first()
            if duplicate:
                flash("這一則註解已經送出過，沒有重複新增。", "info")
            else:
                comment_service.add_comment(teacher, student, output, paragraph, text)
                flash("註解已送出，學生會收到通知。")  # 12-28 大測試 T-23：送出後原本沒有任何提示
    except comment_service.CommentError as exc:
        program = db.session.get(AdmissionProgram, output.content_json.get("program_id"))
        return _render_edit(teacher, student, program, output, comment_error=str(exc)), 400
    if request.args.get("from_portfolio") == "1":
        # 處理完跳到「看學生備審 A4」（T-19）
        return redirect(url_for("teacher.portfolio_preview", student_id=student.id,
                                output_id=output.id, _anchor=f"portfolio-paragraph-{paragraph}"))
    # 處理完跳到「從通知開學生自傳」（T-20）
    return redirect(url_for("teacher.autobiography_latest", student_id=student.id,
                            program_id=output.content_json.get("program_id"), _anchor=f"paragraph-{paragraph}"))


# ┌ 送出動作：導師回覆、標記已處理或改回待處理。（屬於「審閱學生自傳（用學號開）」頁面上的按鈕或表單；函式名 autobiography_comment_action）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /teacher/autobiography-comments/<int:comment_id>/<action>
# │ 誰能用：導師（看上面的 @role_required）
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、自傳段落意見（AutobiographyComment）、導師班級關係（ClassAdvisor）、通知（Notification）、學生基本資料（StudentProfile）、使用者帳號（User）、使用者身分組（UserIdentity）
# │ 主要規則在：app/services/autobiography_comment_service.py 的 reply()、app/services/autobiography_comment_service.py 的 set_resolved()、app/services/teacher_scope.py 的 can_view_student()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 T-22 審閱學生自傳（用學號開）｜程式（送出動作）
@teacher_bp.post("/teacher/autobiography-comments/<int:comment_id>/<action>")
@role_required("teacher")
def autobiography_comment_action(comment_id, action):
    """導師回覆、標記已處理或改回待處理。"""
    teacher = get_current_user()
    comment = db.session.get(AutobiographyComment, comment_id)
    if not comment or comment.parent_id or action not in {"reply", "resolve", "reopen"}:
        # 找不到這筆資料，顯示「找不到」（404）
        abort(404)
    student = _student_or_403(teacher, comment.student_id)
    try:
        if action == "reply":
            comment_service.reply(teacher, comment, request.form.get("text"))
        else:
            comment_service.set_resolved(teacher, comment, action == "resolve")
    except comment_service.CommentError as exc:
        # 12-28 大測試 T-12：回覆空白或太長，原本整頁換成錯誤頁；改成回到那一段並在上方提示
        flash(f"回覆沒有送出：{exc}", "warning")
        return redirect(url_for("teacher.autobiography_latest", student_id=student.id, program_id=comment.program_id,
                                _anchor=f"paragraph-{comment.paragraph}"))
    # 12-28 大測試 T-23：回覆、標記已處理後原本沒有任何提示
    flash({"reply": "回覆已送出，學生會收到通知。", "resolve": "已標記為處理完成。", "reopen": "已改回待處理。"}[action])
    # 處理完跳到「從通知開學生自傳」（T-20）
    return redirect(url_for("teacher.autobiography_latest", student_id=student.id, program_id=comment.program_id,
                            _anchor=f"paragraph-{comment.paragraph}"))


# ┌ 送出動作：B18：導師修正學生的插大目標（日期、考科打錯）並留言；不蓋掉學生備註，修改寫進操作紀錄。（屬於「看學生實習履歷」頁面上的按鈕或表單；函式名 transfer_plan_update）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /teacher/students/<int:student_id>/transfer-plans/<int:plan_id>
# │ 誰能用：導師（看上面的 @role_required）
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、導師班級關係（ClassAdvisor）、學生基本資料（StudentProfile）、轉學考計畫（TransferPlan）、轉學考準備科目（TransferPlanSubject）、使用者帳號（User）、使用者身分組（UserIdentity）
# │ 主要規則在：app/services/audit_service.py 的 record()、app/services/teacher_scope.py 的 can_view_student()、app/services/transfer_plan.py 的 apply_subjects()、app/services/transfer_plan.py 的 parse_plan_form()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 T-12 看學生實習履歷｜程式（送出動作）
@teacher_bp.post("/teacher/students/<int:student_id>/transfer-plans/<int:plan_id>")
@role_required("teacher")
def transfer_plan_update(student_id, plan_id):
    """B18：導師修正學生的插大目標（日期、考科打錯）並留言；不蓋掉學生備註，修改寫進操作紀錄。"""
    teacher = get_current_user()
    student = db.session.get(User, student_id)
    plan = db.session.get(TransferPlan, plan_id)
    if not student or not can_view_student(teacher, student) or not plan or plan.student_id != student.id:
        # 沒有權限就擋下來，顯示「沒有權限」（403）
        abort(403)
    try:
        fields, names = transfer_plan_service.parse_plan_form(request.form)
    except transfer_plan_service.PlanFormError as exc:
        # 送來的資料格式不對，顯示錯誤（400）
        abort(400, description=str(exc))
    fields.pop("note", None)
    before = {"exam_date": str(plan.exam_date), "subjects": [s.name for s in plan.subjects]}
    for key, value in fields.items():
        setattr(plan, key, value)
    transfer_plan_service.apply_subjects(plan, names)
    plan.teacher_note = (request.form.get("teacher_note") or "").strip()[:2000] or None
    plan.updated_by_id = teacher.id
    audit_service.record(teacher, "transfer_plan.teacher_update", "transfer_plan", plan.id,
                         detail={"before": before, "after": {"exam_date": str(plan.exam_date), "subjects": names}})
    # 到這一行才真的存進資料庫（前面都只是準備）
    db.session.commit()
    # 處理完跳到「學生個人資料（導師）」（T-10）
    return redirect(url_for("teacher.student_detail", student_id=student.id, _anchor=f"transfer-plan-{plan.id}"))


# ┌ 審閱學生自傳（用學號開）
# │ 這是什麼：使用者打開就會看到的頁面；相容捷徑：依學號或學生 ID 導向該學生最新一版自傳審閱頁面。
# │ 網址：GET /teacher/autobiography/review/<student_identifier>
# │ 誰能用：導師（看上面的 @role_required）
# │ 讀寫的資料表：導師班級關係（ClassAdvisor）、學習歷程產出（LearningProfileOutput）、學生基本資料（StudentProfile）、學生升學目標（StudentTarget）、使用者帳號（User）、使用者身分組（UserIdentity）
# │ 主要規則在：app/services/teacher_scope.py 的 can_view_student()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 T-22 審閱學生自傳（用學號開）｜程式
@teacher_bp.get("/teacher/autobiography/review/<student_identifier>")
@role_required("teacher")
def autobiography_review_shortcut(student_identifier):
    """相容捷徑：依學號或學生 ID 導向該學生最新一版自傳審閱頁面。"""
    teacher = get_current_user()
    student = None
    if str(student_identifier).isdigit():
        student = db.session.get(User, int(student_identifier))
    if not student:
        student = User.query.filter_by(username=str(student_identifier)).first()
    if not student or not can_view_student(teacher, student):
        abort(404)
    from app.services import target_preferences
    from app.services.autobiography_service import OUTPUT_TYPE
    shown = target_preferences.display_rows(student)
    # 12-02 使用者：一律先開第 1 志願的自傳（原本開最新存的那一份，可能是別的校系）
    if shown and shown[0][0].program:
        first_draft = latest_draft(student, shown[0][0].program)
        if first_draft:
            return redirect(url_for("teacher.autobiography_edit", student_id=student.id, output_id=first_draft.id))
    output = (
        LearningProfileOutput.query.filter_by(student_id=student.id, output_type=OUTPUT_TYPE)
        .order_by(LearningProfileOutput.id.desc())
        .first()
    )
    if output:
        # 處理完跳到「審閱學生自傳」（T-18）
        return redirect(url_for("teacher.autobiography_edit", student_id=student.id, output_id=output.id))
    # 11-30 截圖時發現：原本寫 user_id、admission_program、draft_or_create，三個都不存在，打開就 500。
    # 學生還沒有自傳時，交給「依校系打開最新一版」的頁面處理（那裡會說明還沒有自傳）。
    # 12-02 使用者：原本挑最早加入的目標，不是第 1 志願；改用和導師名單同一份順序（志願序第 1 個優先）
    target = shown[0][0] if shown else None
    if target:
        # 處理完跳到「從通知開學生自傳」（T-20）
        return redirect(url_for("teacher.autobiography_latest", student_id=student.id, program_id=target.rule_version_id))
    # 找不到這筆資料，顯示「找不到」（404）
    abort(404)
