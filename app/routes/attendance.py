
# 【這個檔案有哪些功能】報告時在 Antigravity 按 Ctrl+Shift+F 搜尋編號（例如 S-06）就能找到畫面、程式、資料表三層。
#   S-05 缺曠記錄（/student/attendance-records）
#   T-01 學生缺曠紀錄（/teacher/students/<int:student_id>/attendance-records）
# 每個函式上方都有「┌ … 現場要改的話」說明：先看那段，再照著改。
# 接收缺曠資料匯入請求，從表單進入核對及保存流程。
import re

from flask import Blueprint, abort, g, redirect, render_template, request, url_for
from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.models import AttendanceSummary, User
from app.routes.main import get_current_user, role_required
from app.services import input_guard, attendance_import as service
from app.services import audit_service, screenshot_reader, teacher_scope


attendance_bp = Blueprint("attendance", __name__)


def _render(user, *, rows=None, error=None, status=200, student=None, from_award=False, daily=None, preview_only=False, source_range=None, derived=False, unread=None, changes=None, ask_single_term=False, owner_notes=None):
    if rows and changes is None and not preview_only and student is None:
        changes = _term_changes(user, rows)
    records = AttendanceSummary.query.filter_by(student_id=(student or user).id).order_by(
        AttendanceSummary.school_year.desc(), AttendanceSummary.semester.desc()
    ).all()
    choices = [(record.school_year * 10 + record.semester, record.school_year, record.semester)
               for record in records]
    start = end = None
    range_error = None
    if request.method == "GET":
        try:
            start = _selected_term("from_term")
            end = _selected_term("to_term")
            if start and end and start > end:
                raise ValueError("起始學年期不能晚於結束學年期。")
            records = [record for record, (term, _, _) in zip(records, choices)
                       if (start is None or term >= start) and (end is None or term <= end)]
        except ValueError as exc:
            range_error = str(exc)
            records = []
            status = 400
    response = render_template(
        "attendance_import.html", user=user, absence_labels=service.ABSENCE_LABELS, hours_labels=service.HOURS_LABELS,
        records=records, rows=rows, error=error, student=student, from_award=from_award,
        term_choices=choices, from_term=start, to_term=end, range_error=range_error,
        daily=daily, preview_only=preview_only, source_range=source_range, derived=derived,
        unread=unread or [], changes=changes or [], ask_single_term=ask_single_term, owner_notes=owner_notes or g.get("attendance_owner_notes") or [],
    )
    return response, status, {"Cache-Control": "no-store"}


def _term_changes(user, rows):
    """這次要存的學期如果已經有資料，列出「原本 → 新的」。舊截圖重傳會讓數字變少，要讓學生看得到。"""
    changes = []
    for draft in rows:
        try:
            row = service.validated_row({key: str(value) for key, value in draft.items() if value is not None})
        except ValueError:
            continue   # 還沒填完整的先不比，按下確認時會再比一次
        year, semester = row.pop(service.YEAR), row.pop(service.TERM)
        saved = AttendanceSummary.query.filter_by(student_id=user.id, school_year=year, semester=semester).one_or_none()
        if saved is None:
            continue
        items = service.totals_diff(saved.totals, service.merged_totals(saved.totals, row))
        if any(item["old"] is not None for item in items):   # 只是補上原本沒有的格子，不用再問一次
            changes.append({"term": f"{year}{semester}", "school_year": year, "semester": semester, "items": items,
                            "fewer": any(item["fewer"] for item in items)})
    return changes


def _selected_term(parameter):
    value = request.args.get(parameter, "")
    if not value:
        return None
    if not re.fullmatch(r"[1-9][0-9]{0,2}[12]", value):
        raise ValueError("請選擇有效的學年期。")
    return int(value)


def _split_by_term(user, text, daily, *, from_award=False, source_range=None):
    """跨學期的逐日明細：依日期分學期算出合計給學生核對（11-29）；算不出來回傳 None。"""
    rows = service.totals_by_term(daily)
    terms = {(row[service.YEAR], row[service.TERM]) for row in rows}
    if len(terms) < 2 and not daily.get("overlong_span"):
        return None
    if not rows:
        return None
    gaps = service.printed_total_gaps(text, rows)
    error = None
    if gaps:   # 有哪一天沒讀到，加總就會少；不能讓學生以為是對的
        error = ("逐日加總和原檔最下面的合計不一樣，請對照原檔修改再確認："
                 + "、".join(f"{label}原檔 {printed}、加總 {total}" for label, printed, total in gaps) + "。")
    return _render(user, rows=rows, daily=daily, from_award=from_award, source_range=source_range, derived=True, error=error)


def _preview_source(user, text, *, from_award=False, pdf=False):
    daily = None
    source_range = None
    try:
        if not pdf and len(text) > 100000:
            raise ValueError("貼上的內容過長，請縮短校方查詢範圍。")
        daily = service.daily_table(text)
        start, end = service.source_term_range(text)
        if start and end and start != end:
            source_range = (start, end)
        preview_only = bool(daily and (source_range or daily["invalid_dates"] or daily["overlong_span"]))
        if daily and preview_only and (split := _split_by_term(user, text, daily, from_award=from_award, source_range=source_range)):
            return split
        rows = service.parse_totals(text, allow_range_preview=preview_only)
    except service.NoTotals as error:
        if daily and (split := _split_by_term(user, text, daily, from_award=from_award, source_range=source_range)):
            return split
        if daily:
            return _render(user, rows=[{}], daily=daily, preview_only=True, from_award=from_award, source_range=source_range)
        if pdf:
            return _render(user, rows=[{}], error="無法辨識這份 PDF 的合計欄位。請對照 PDF 填寫一個學期的合計，或改貼上校方表格。")
        return _render(user, error=str(error), status=400, from_award=from_award)
    except ValueError as error:
        if daily:
            return _render(user, rows=[{}], daily=daily, preview_only=True, error=str(error),
                           from_award=from_award, source_range=source_range)
        return _render(user, error=str(error), status=400, from_award=from_award)
    return _render(user, rows=rows, daily=daily, preview_only=preview_only,
                   from_award=from_award, source_range=source_range)


def review_pasted_totals(user, text, *, from_award=False):
    return _preview_source(user, text, from_award=from_award)


def review_attendance_pdf(user, text, *, from_award=False):
    try:
        g.attendance_owner_notes = screenshot_reader.attendance_owner_notes(text, _student_no(user))
    except ValueError as error:
        return _render(user, error=str(error), status=400)
    return _preview_source(user, text, from_award=from_award, pdf=True)


# ┌ 缺曠記錄
# │ 這是什麼：使用者打開就會看到的頁面
# │ 網址：GET、POST /student/attendance-records
# │ 誰能用：學生（看上面的 @role_required）
# │ 畫面檔：app/templates/attendance_import.html
# │ 讀寫的資料表：缺曠學期合計（AttendanceSummary）
# │ 主要規則在：app/services/attendance_import.py 的 daily_table()、app/services/attendance_import.py 的 parse_totals()、app/services/attendance_import.py 的 pdf_text()、app/services/attendance_import.py 的 source_term_range()、app/services/attendance_import.py 的 totals_by_term()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/attendance_import.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 S-05 缺曠記錄｜程式
@attendance_bp.route("/student/attendance-records", methods=["GET", "POST"])
@role_required("student")
def records():
    user = get_current_user()
    if request.method == "GET":
        return _render(user)
    uploaded = request.files.get("file")
    if not uploaded or not uploaded.filename:
        return review_pasted_totals(user, request.form.get("pasted_table", ""))
    try:
        if not uploaded.filename.lower().endswith(".pdf"):
            # 12-17：截圖在本機讀，不送外部 AI；圖片讀完就丟，只留學生確認的合計
            return _review_image(user, screenshot_reader.load_images(
                uploaded.filename, uploaded.read(screenshot_reader.MAX_BYTES + 1))[0])
        content = uploaded.read(service.MAX_BYTES + 1)
        if len(content) > service.MAX_BYTES:
            raise ValueError("PDF 檔案須小於或等於 5 MB。")
        input_guard.check_file_content(uploaded.filename, content)   # 空檔、改副檔名的，說明和獎懲頁一致
        text = service.pdf_text(content)
        plain = screenshot_reader.clean(text)
        has_absence_words = any(label in plain for label in service.ABSENCE_LABELS)
        if len(plain) < 20 and not has_absence_words:   # 12-28：掃描的 PDF 沒有文字，改成看圖
            return _review_image(user, screenshot_reader.pdf_as_one_image(content))
        if "獎懲" in plain and "事由" in plain:
            raise ValueError(screenshot_reader.AWARD_FILE_MESSAGE)
        if not has_absence_words and len(plain) < 400:      # 只有頁首頁尾幾行字（瀏覽器列印截圖會這樣）：內容可能是圖，也看圖試試
            return _review_image(user, screenshot_reader.pdf_as_one_image(content))
        if not has_absence_words and not service.looks_like_school_attendance(text):
            raise ValueError("這份 PDF 看起來不是學校的缺曠記錄。請在學校「缺曠記錄查詢」頁另存 PDF，再上傳一次。")
    except ValueError as error:
        return _render(user, error=str(error), status=400)
    return review_attendance_pdf(user, text)


def _student_no(user):
    return user.student_profile.student_no if user.student_profile else None


def _review_image(user, image):
    row, unread = screenshot_reader.read_attendance(image, _student_no(user))
    return _render(user, rows=[row], unread=unread, ask_single_term=service.YEAR not in row,
                   owner_notes=["請確認這是自己的資料：學校的缺曠頁通常沒有印學號，系統分不出是誰的。"])


# ┌ 送出動作：按下「確認」類按鈕後的處理（屬於「缺曠記錄」頁面上的按鈕或表單；函式名 confirm）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /student/attendance-records/confirm
# │ 誰能用：學生（看上面的 @role_required）
# │ 畫面檔：app/templates/attendance_import.html
# │ 讀寫的資料表：缺曠學期合計（AttendanceSummary）、操作稽核紀錄（AuditLog）
# │ 主要規則在：app/services/attendance_import.py 的 check_terms()、app/services/attendance_import.py 的 merged_totals()、app/services/attendance_import.py 的 validated_row()、app/services/audit_service.py 的 record()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/attendance_import.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 S-05 缺曠記錄｜程式（送出動作）
@attendance_bp.post("/student/attendance-records/confirm")
@role_required("student")
def confirm():
    user = get_current_user()
    years = request.form.getlist(service.YEAR)
    if not 1 <= len(years) <= service.MAX_TERMS:
        # 送來的資料格式不對，顯示錯誤（400）
        abort(400)
    fields = (service.YEAR, service.TERM, *service.FORM_LABELS)
    columns = {field: request.form.getlist(field) or [""] * len(years) for field in fields}
    if any(len(values) != len(years) for values in columns.values()):
        abort(400)
    drafts = [dict(zip(fields, values)) for values in zip(*columns.values())]
    try:
        rows = [service.validated_row(draft) for draft in drafts]
        service.check_terms(rows)
    except ValueError as error:
        return _render(user, rows=drafts, error=str(error), status=400)

    # 同學期已有資料、而且學生還沒看過差異，就先列出來請他確認，不直接蓋掉
    changes = _term_changes(user, drafts)
    if any(change["term"] not in request.form.getlist("seen_change") for change in changes):
        return _render(user, rows=drafts, changes=changes, status=409,
                       error="這個學期之前存過，數字不一樣。請看下面的差異，確定要更新再按一次確認。")

    try:
        for row in sorted(rows, key=lambda row: (row[service.YEAR], row[service.TERM])):
            year = row.pop(service.YEAR)
            semester = row.pop(service.TERM)
            summary = AttendanceSummary.query.filter_by(
                student_id=user.id, school_year=year, semester=semester
            ).with_for_update().one_or_none()
            if summary is None:
                summary = AttendanceSummary(student_id=user.id, school_year=year, semester=semester)
                db.session.add(summary)
            summary.totals = service.merged_totals(summary.totals, row)
            summary.source = "student"
        audit_service.record(user, "attendance.import", "attendance_summary")
        # 到這一行才真的存進資料庫（前面都只是準備）
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return _render(user, rows=drafts, error="儲存時同學期資料已更新，請重新核對再確認。", status=409)
    # 處理完跳到「缺曠記錄」（S-05）
    return redirect(url_for("attendance.records", saved=1))


# ┌ 學生缺曠紀錄
# │ 這是什麼：使用者打開就會看到的頁面
# │ 網址：GET /teacher/students/<int:student_id>/attendance-records
# │ 誰能用：導師（看上面的 @role_required）
# │ 畫面檔：app/templates/attendance_import.html
# │ 讀寫的資料表：缺曠學期合計（AttendanceSummary）、操作稽核紀錄（AuditLog）、導師班級關係（ClassAdvisor）、學生基本資料（StudentProfile）、使用者帳號（User）、使用者身分組（UserIdentity）
# │ 主要規則在：app/services/audit_service.py 的 record()、app/services/teacher_scope.py 的 can_view_student()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/attendance_import.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 T-01 學生缺曠紀錄｜程式
@attendance_bp.get("/teacher/students/<int:student_id>/attendance-records")
@role_required("teacher")
def advisor_records(student_id):
    teacher = get_current_user()
    student = db.session.get(User, student_id)
    if student is None or not teacher_scope.can_view_student(teacher, student):
        # 沒有權限就擋下來，顯示「沒有權限」（403）
        abort(403)
    audit_service.record(teacher, "attendance.view", "student", student.id, commit=True)
    return _render(teacher, student=student)
