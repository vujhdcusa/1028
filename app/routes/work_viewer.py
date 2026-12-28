"""導師、科主任在學生頁上直接看作品內容（2026-12-28）。規則集中在 app/services/work_viewer.py。"""

# 【這個檔案有哪些功能】報告時在 Antigravity 按 Ctrl+Shift+F 搜尋編號就能找到畫面、程式、資料表三層。
#   T-31 直接看學生作品（/teacher/students/<int:student_id>/works/<kind>）
#   F-36 直接看學生作品（科主任）（/staff/students/<int:student_id>/works/<kind>）
#   A-06 直接看學校的空白表（/admin/required-forms/<int:form_id>/view）
#   S-60 直接看學校的空白表（/targets/<int:program_id>/blank-forms/<int:number>）
from flask import Blueprint, abort, render_template, request, url_for

from app.extensions import db
from app.models import AdmissionProgram, AdmissionRequiredForm, User
from app.routes.main import get_current_user, role_required
from app.services import audit_service, work_viewer as works

work_viewer_bp = Blueprint("work_viewer", __name__)
KINDS = ("portfolio", "resume", "form", "upload")


@work_viewer_bp.app_template_global()
def student_work_groups(student, teacher=True):
    """畫面用：這位學生有哪些作品可以直接看（導師學生頁、科主任學生頁共用）。"""
    endpoint = "work_viewer.teacher_work" if teacher else "work_viewer.staff_work"
    result = works.groups(student, teacher)
    for group in result:
        for item in group["items"]:
            ids = {key: item[key] for key in ("program", "number", "upload") if key in item}
            item["url"] = url_for(endpoint, student_id=student.id, kind=item["kind"], **ids)
            item["download_url"] = _download_url(student, item, teacher)
    return result


def _download_url(student, item, teacher):
    if item["kind"] == "form":
        return url_for(f"school_form_view.{'teacher' if teacher else 'staff'}_file", student_id=student.id,
                       program_id=item["program"], number=item["number"])
    if item["kind"] == "upload" and item["sub"] == "實習履歷":        # 科主任沒有這個下載網址，只能在頁面上看
        return url_for("teacher.internship_resume_upload_file", student_id=student.id, upload_id=item["upload"]) if teacher else None
    if item["kind"] == "upload":
        return url_for(f"package_upload.{'teacher' if teacher else 'staff'}_file", student_id=student.id, upload_id=item["upload"])
    return None


def _show(student, kind, teacher):
    if kind not in KINDS:
        abort(404)
    shown, reason = None, ""
    if kind == "portfolio":
        from app.services import portfolio_view
        program = works.program_of(student, request.args.get("program", type=int)) or abort(404)
        # 顯示畫面：app/templates/work_portfolio_frame.html
        return render_template("work_portfolio_frame.html", student=student, user=student, program=program,
                               data=portfolio_view.build(student, program),
                               document_endpoint="teacher.document_view" if teacher else "staff.chief_document_view")
    if kind == "resume":
        from app.services import student_rules
        reason = student_rules.internship_share_note(student) if teacher else None
        if not reason:
            shown, reason = works.resume(student), "學生還沒有存過實習履歷。"
    elif kind == "form":
        program = works.program_of(student, request.args.get("program", type=int)) or abort(404)
        shown, reason = works.school_form(student, program, request.args.get("number", type=int) or 0)
        reason = reason or "學生還沒有填這張表。"
    else:
        shown = works.upload(works.upload_row(student, request.args.get("upload", type=int), teacher) or abort(404))
    # 顯示畫面：app/templates/work_pages_frame.html
    return render_template("work_pages_frame.html", student=student, shown=shown, reason=reason)


# ┌ 直接看學生作品
# │ 這是什麼：導師學生頁「看作品」那一塊裡面的內容（備審 A4、實習履歷、上傳的 Word、學校表件），只能看不能改
# │ 網址：GET /teacher/students/<int:student_id>/works/<kind>
# │ 誰能用：導師（只限自己班的學生；實習履歷專四才開放）
# │ 畫面檔：app/templates/work_portfolio_frame.html、work_pages_frame.html
# │ 主要規則在：app/services/work_viewer.py、app/services/teacher_scope.py 的 can_view_student()
# 功能 T-31 直接看學生作品｜程式
@work_viewer_bp.get("/teacher/students/<int:student_id>/works/<kind>")
@role_required("teacher")
def teacher_work(student_id, kind):
    from app.services.teacher_scope import NOT_YOUR_STUDENT, can_view_student
    student = db.session.get(User, student_id)
    if not student or not can_view_student(get_current_user(), student):
        # 沒有權限就擋下來，顯示「沒有權限」（403）
        abort(403, description=NOT_YOUR_STUDENT)
    return _show(student, kind, teacher=True)


# ┌ 直接看學生作品（科主任）
# │ 這是什麼：科主任學生頁最上面那一塊的內容，和導師看到的一樣；打開會寫入操作紀錄
# │ 網址：GET /staff/students/<int:student_id>/works/<kind>
# │ 誰能用：科主任、副主任（科助不行）
# │ 畫面檔：app/templates/work_portfolio_frame.html、work_pages_frame.html
# │ 主要規則在：app/services/work_viewer.py、app/services/staff_roles.py 的 is_chief()
# 功能 F-36 直接看學生作品（科主任）｜程式
@work_viewer_bp.get("/staff/students/<int:student_id>/works/<kind>")
@role_required("staff")
def staff_work(student_id, kind):
    from app.services import staff_roles
    user = get_current_user()
    if not staff_roles.is_chief(user):
        # 科助不能看（2026-11-29 使用者決定）
        abort(403)
    student = db.session.get(User, student_id)
    if not student or student.role != "student" or not student.student_profile:
        abort(404)
    page = _show(student, kind, teacher=False)
    if not request.args.get("again"):       # 等 Word 轉檔時會自動重新整理，不要每次都記一筆
        audit_service.record(user, "staff.work_view", "user", student.id, {"kind": kind}, commit=True)
    return page


def _show_blank(item, year):
    shown, reason = works.blank(item, year)
    # 顯示畫面：app/templates/work_pages_frame.html
    return render_template("work_pages_frame.html", shown=shown, reason=reason, form=item)


# ┌ 直接看學校的空白表（管理員）
# │ 這是什麼：Word、PDF 空白表變成頁面，不用下載；待核准的也看得到，核准前可以對照
# │ 網址：GET /admin/required-forms/<int:form_id>/view；誰能用：系統管理員
# │ 畫面檔：app/templates/work_pages_frame.html
# │ 主要規則在：app/services/work_viewer.py 的 blank()
# 功能 A-06 二技升學校系｜程式
@work_viewer_bp.get("/admin/required-forms/<int:form_id>/view")
@role_required("admin")
def admin_blank_form(form_id):
    row = db.session.get(AdmissionRequiredForm, form_id) or abort(404)
    from app.services.admission_required_forms import row_item
    return _show_blank(row_item(row.program, row), row.program.admission_year)


# ┌ 直接看學校的空白表（學生、導師、科辦）
# │ 這是什麼：備審準備頁「看空白表」；只看得到已開放校系、已核准的表
# │ 網址：GET /targets/<int:program_id>/blank-forms/<int:number>；誰能用：登入的使用者
# │ 畫面檔：app/templates/work_pages_frame.html
# │ 主要規則在：app/services/work_viewer.py 的 blank()
# 功能 S-60 備審準備｜程式
@work_viewer_bp.get("/targets/<int:program_id>/blank-forms/<int:number>")
@role_required("student", "teacher", "staff", "admin")
def blank_form(program_id, number):
    from app.services.admission_required_forms import required_forms
    program = db.session.get(AdmissionProgram, program_id)
    if not program or program.status != "published" and get_current_user().role != "admin":
        abort(404)
    forms = required_forms(program)
    items = forms["items"] if forms else ()
    if not 1 <= number <= len(items):
        abort(404)
    return _show_blank(items[number - 1], program.admission_year)
