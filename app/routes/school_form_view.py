"""導師、科主任下載學生線上填的學校指定表件（2026-12-28）。規則集中在 app/services/school_form_view.py。"""

# 【這個檔案有哪些功能】報告時在 Antigravity 按 Ctrl+Shift+F 搜尋編號就能找到畫面、程式、資料表三層。
#   T-30 下載學生填的學校表件（/teacher/students/<int:student_id>/targets/<int:program_id>/school-forms/<int:number>）
#   F-35 下載學生填的學校表件（科主任）（/staff/students/<int:student_id>/targets/<int:program_id>/school-forms/<int:number>）
from io import BytesIO

from flask import Blueprint, abort, flash, redirect, send_file, url_for

from app.extensions import db
from app.models import AdmissionProgram, User
from app.routes.main import get_current_user, role_required
from app.services import audit_service, package_uploads, school_form_view as view

school_form_view_bp = Blueprint("school_form_view", __name__)


@school_form_view_bp.app_template_global()
def student_school_forms(student, program):
    """畫面用：這位學生在這個校系的指定表件填了沒（導師學生頁、科主任學生頁共用）。"""
    return view.rows(student, program) if package_uploads.in_preferences(student.id, program.id) else []


def _send(user, student, program_id, number, back):
    program = db.session.get(AdmissionProgram, program_id)
    if not program or not package_uploads.in_preferences(student.id, program.id):
        abort(404)   # 和畫面列出來的一致：只看得到志願序裡的校系
    result, reason = view.download(student, program, number)
    if reason:
        # 畫面上方跳出的提示訊息：要改字就改 app/services/school_form_view.py 引號裡的中文
        flash(reason, "error")
        return redirect(back)
    if result is None:
        abort(404)
    audit_service.record(user, "staff.school_form_download", "admission_program", program.id,
                         {"student_id": student.id, "number": number}, commit=True)
    # 把檔案傳給使用者下載；download_name= 後面是下載時的檔名
    return send_file(BytesIO(result["content"]), as_attachment=True, download_name=result["name"], mimetype=result["mimetype"])


# ┌ 下載學生填的學校表件
# │ 這是什麼：跟著主功能走的附屬網址；下載學生在系統上填好的學校指定表件（學校的原始格式），只能看不能改
# │ 網址：GET /teacher/students/<int:student_id>/targets/<int:program_id>/school-forms/<int:number>
# │ 誰能用：導師（只限自己班的學生）
# │ 讀寫的資料表：學生線上填的學校指定表件（StudentSchoolForm）、操作稽核紀錄（AuditLog）、學生升學目標（StudentTarget）
# │ 主要規則在：app/services/school_form_view.py 的 download()、app/services/teacher_scope.py 的 can_view_student()
# │ 現場要改的話：
# │   ・改判斷規則 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改本函式開頭的身分檢查
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 T-30 下載學生填的學校表件｜程式
@school_form_view_bp.get("/teacher/students/<int:student_id>/targets/<int:program_id>/school-forms/<int:number>")
@role_required("teacher")
def teacher_file(student_id, program_id, number):
    from app.services.teacher_scope import NOT_YOUR_STUDENT, can_view_student
    teacher, student = get_current_user(), db.session.get(User, student_id)
    if not student or not can_view_student(teacher, student):
        # 沒有權限就擋下來，顯示「沒有權限」（403）
        abort(403, description=NOT_YOUR_STUDENT)
    return _send(teacher, student, program_id, number,
                 url_for("teacher.student_detail", student_id=student.id, _anchor=f"teacher-target-{program_id}"))


# ┌ 下載學生填的學校表件（科主任）
# │ 這是什麼：跟著主功能走的附屬網址；下載學生在系統上填好的學校指定表件（學校的原始格式），只能看不能改
# │ 網址：GET /staff/students/<int:student_id>/targets/<int:program_id>/school-forms/<int:number>
# │ 誰能用：科主任、副主任（科助不行）
# │ 讀寫的資料表：學生線上填的學校指定表件（StudentSchoolForm）、操作稽核紀錄（AuditLog）、學生升學目標（StudentTarget）
# │ 主要規則在：app/services/school_form_view.py 的 download()、app/services/staff_roles.py 的 is_chief()
# │ 現場要改的話：
# │   ・改判斷規則 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改本函式開頭的身分檢查
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 F-35 下載學生填的學校表件（科主任）｜程式
@school_form_view_bp.get("/staff/students/<int:student_id>/targets/<int:program_id>/school-forms/<int:number>")
@role_required("staff")
def staff_file(student_id, program_id, number):
    from app.services import staff_roles
    user = get_current_user()
    if not staff_roles.is_chief(user):
        # 科助不能看（比照自傳與學生自己上傳的備審）
        abort(403)
    student = db.session.get(User, student_id)
    if not student or student.role != "student" or not student.student_profile:
        abort(404)
    return _send(user, student, program_id, number,
                 url_for("staff.chief_student_detail", student_id=student.id, _anchor="school-forms"))
