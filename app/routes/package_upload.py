"""學生上傳自己改好的備審（2026-12-28 使用者：「備審上傳 Word 要加，PDF 刪掉」）。

學生在某個目標校系的備審頁把 Word 改好的最後版本傳回來；導師在那位學生的「備審送審」分頁、科主任與副主任在學生資料頁看得到。
存檔、檢查、預覽沿用實習履歷上傳（app/services/internship_uploads.py），規則集中在 app/services/package_uploads.py。
誰看得到：本人、班導（只限自己班）、科主任與副主任；科助一律看不到（比照自傳與實習履歷）。歷史版本全部保留，不提供刪除。
"""

# 【這個檔案有哪些功能】報告時在 Antigravity 按 Ctrl+Shift+F 搜尋編號就能找到畫面、程式、資料表三層。
#   S-57 備審資料（送出動作：/student/targets/<int:program_id>/package-upload）
#   S-78 看上傳的備審（/student/package-uploads/<int:upload_id>/view）
#   S-79 上傳備審的單頁圖（/student/package-uploads/<int:upload_id>/page/<int:number>）
#   S-80 上傳備審直接顯示（/student/package-uploads/<int:upload_id>/inline）
#   S-81 下載上傳的備審（/student/package-uploads/<int:upload_id>）
#   T-26 看學生上傳的備審（/teacher/students/<int:student_id>/package-uploads/<int:upload_id>/view）
#   T-27 學生上傳備審的單頁圖、T-28 學生上傳備審直接顯示、T-29 下載學生上傳的備審
#   F-31 看學生上傳的備審（科主任）（/staff/students/<int:student_id>/package-uploads/<int:upload_id>/view）
#   F-32 學生上傳備審的單頁圖（科主任）、F-33 學生上傳備審直接顯示（科主任）、F-34 下載學生上傳的備審（科主任）
from flask import Blueprint, abort, flash, redirect, render_template, request, send_file, url_for

from app.extensions import db
from app.models import AdmissionProgram, LearningProfileOutput, StudentTarget, User
from app.routes.main import get_current_user, role_required
from app.services import audit_service, package_uploads as uploads

package_upload_bp = Blueprint("package_upload", __name__)


@package_upload_bp.app_template_global()
def package_upload_open(student, program):
    """畫面用：這個校系現在能不能上傳（要在志願序裡；收藏的不行，因為導師看不到）。"""
    return uploads.in_preferences(student.id, program.id)


@package_upload_bp.app_template_global()
def package_uploads_for(student, program):
    """畫面用：這位學生在這個校系上傳過的備審，新的在上面（學生備審頁、導師學生頁、科主任學生頁共用）。"""
    return uploads.list_for(student, program)


def _program_label(row):
    program = db.session.get(AdmissionProgram, uploads.program_id_of(row) or 0)
    return f"{program.school_name} {program.department_name}" if program else "備審"


def _view(user, owner, row, nav, back_url, back_label, endpoint, **ids):
    """三種身分共用同一個檢視頁（app/templates/internship_upload_view.html），只差上一頁與下載網址。"""
    shown = uploads.preview(row)
    # 顯示畫面：app/templates/internship_upload_view.html
    return render_template("internship_upload_view.html", user=user, owner=owner, row=row, current_nav=nav,
                           kind_label="備審", state=shown["state"], docx_html=shown["docx_html"], pages=shown["pages"],
                           page_url_base=url_for(f"package_upload.{endpoint}_page", upload_id=row.id, number=1, **ids)[:-1],
                           back_url=back_url, back_label=back_label,
                           download_url=url_for(f"package_upload.{endpoint}_file", upload_id=row.id, **ids),
                           inline_url=url_for(f"package_upload.{endpoint}_inline", upload_id=row.id, **ids))


def _page_image(row, number):
    image = uploads.page_image_path(row, number)
    if not image:
        # 找不到這筆資料，顯示「找不到」（404）
        abort(404)
    # 把檔案傳給使用者下載或顯示；備審有個資，只准這個人自己的瀏覽器暫存（private），中間的代理伺服器不能存
    response = send_file(image, mimetype="image/png", max_age=3600)
    response.cache_control.public = False
    response.cache_control.private = True
    return response


def _download(row):
    path = uploads.path_of(row)
    if not path:
        # 找不到這筆資料，顯示「找不到」（404）
        abort(404)
    content = row.content_json
    # 把檔案傳給使用者下載或顯示；download_name= 後面是下載時的檔名
    return send_file(path, as_attachment=True, download_name=content["name"], mimetype=uploads.MIMETYPES[content["ext"]])


# ---------- 學生：只能傳、看、下載自己的 ----------
# ┌ 送出動作：上傳我改好的備審（屬於「備審資料」頁面上的表單；函式名 student_upload）
# │ 這是什麼：學生在 Word 改好備審後，把最後版本傳回系統給導師看；每次都另存一筆，舊的不會被蓋掉
# │ 網址：POST /student/targets/<int:program_id>/package-upload
# │ 誰能用：學生（只能傳到自己選的目標校系）
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、學習歷程產出（LearningProfileOutput）、學生升學目標（StudentTarget）
# │ 主要規則在：app/services/package_uploads.py 的 save()、app/services/internship_uploads.py 的 save()、app/services/audit_service.py 的 record()
# │ 現場要改的話：
# │   ・改判斷規則、檢查方式（收哪些檔、多大）→ 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改本函式開頭的身分檢查
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 S-57 備審資料｜程式（送出動作）
@package_upload_bp.post("/student/targets/<int:program_id>/package-upload")
@role_required("student")
def student_upload(program_id):
    from app.routes.student import _hold_submit_lock, _selected_target_or_404
    user = get_current_user()
    program = _selected_target_or_404(user, program_id)
    # 12-28 大測試 S-05：同一位學生同時送好幾次（連點）要排隊一個一個來，「10 分鐘 10 份」和「剛剛傳過」才擋得住
    _hold_submit_lock(user.id)
    try:
        row = uploads.save(user, program, request.files.get("package_file"))
    except uploads.SameUploadError:
        # 處理完跳到「備審資料」（S-57）；畫面上的字在 app/templates/student_gap.html
        return redirect(url_for("student.target_gap", program_id=program.id, uploaded="same", _anchor="package-upload"))
    except uploads.UploadError as error:
        # 畫面上方跳出的提示訊息：要改字就改 app/services/package_uploads.py 與 internship_uploads.py 引號裡的中文
        flash(str(error), "error")
        # 處理完跳到「備審資料」（S-57）
        return redirect(url_for("student.target_gap", program_id=program.id, uploaded="fail", _anchor="package-upload"))
    db.session.flush()
    audit_service.record(user, "student.package_upload", "learning_profile_output", row.id,
                         {"name": row.content_json["name"], "size": row.content_json["size"], "program_id": program.id})
    # 到這一行才真的存進資料庫（前面都只是準備）
    db.session.commit()
    uploads.start_pdf_preview(row)   # Word 在背景轉成頁面圖，檢視頁的版面才會和 Word 一樣
    # 處理完跳到「備審資料」（S-57）
    return redirect(url_for("student.target_gap", program_id=program.id, uploaded="ok", _anchor="package-upload"))


def _my_upload(upload_id):
    row = db.session.get(LearningProfileOutput, upload_id)
    if not uploads.is_upload(row) or row.student_id != get_current_user().id:
        abort(404)   # 別人的、或不是備審上傳的編號，一律當作找不到
    return row


# ┌ 看上傳的備審
# │ 這是什麼：使用者打開就會看到的頁面；學生在系統上看自己上傳的備審（Word 轉成頁面圖或網頁，舊版 .doc 只能下載）
# │ 網址：GET /student/package-uploads/<int:upload_id>/view
# │ 誰能用：學生（只能看自己的）
# │ 畫面檔：app/templates/internship_upload_view.html
# │ 讀寫的資料表：學習歷程產出（LearningProfileOutput）、學生升學目標（StudentTarget）
# │ 主要規則在：app/services/package_uploads.py 的 preview()
# │ 現場要改的話：
# │   ・改判斷規則、檢查方式（收哪些檔、多大）→ 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改本函式開頭的身分檢查
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 S-78 看上傳的備審｜程式
@package_upload_bp.get("/student/package-uploads/<int:upload_id>/view")
@role_required("student")
def student_view(upload_id):
    row = _my_upload(upload_id)
    user = get_current_user()
    program_id = uploads.program_id_of(row)
    if program_id and StudentTarget.query.filter_by(student_id=user.id, rule_version_id=program_id).first():
        back = url_for("student.target_gap", program_id=program_id, _anchor="package-upload")
    else:   # 這個校系已經從目標拿掉：上傳的檔還在，回目標校系清單
        back = url_for("student.target_list")
    return _view(user, user, row, "備審資料", back, f"{_program_label(row)} 的備審", "student")


# ┌ 上傳備審的單頁圖
# │ 這是什麼：跟著主功能走的附屬網址；上傳的備審第 N 頁的圖（手機不能內嵌，改成一頁一張圖）
# │ 網址：GET /student/package-uploads/<int:upload_id>/page/<int:number>
# │ 誰能用：學生（只能看自己的）
# │ 讀寫的資料表：學習歷程產出（LearningProfileOutput）
# │ 主要規則在：app/services/internship_uploads.py 的 page_image_path()
# │ 現場要改的話：
# │   ・改判斷規則、檢查方式（收哪些檔、多大）→ 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改本函式開頭的身分檢查
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 S-79 上傳備審的單頁圖｜程式
@package_upload_bp.get("/student/package-uploads/<int:upload_id>/page/<int:number>")
@role_required("student")
def student_page(upload_id, number):
    return _page_image(_my_upload(upload_id), number)


# ┌ 上傳備審直接顯示
# │ 這是什麼：跟著主功能走的附屬網址；Word 轉好的預覽在瀏覽器裡直接顯示
# │ 網址：GET /student/package-uploads/<int:upload_id>/inline
# │ 誰能用：學生（只能看自己的）
# │ 讀寫的資料表：學習歷程產出（LearningProfileOutput）
# │ 主要規則在：app/services/internship_uploads.py 的 inline_pdf()
# │ 現場要改的話：
# │   ・改判斷規則、檢查方式（收哪些檔、多大）→ 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改本函式開頭的身分檢查
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 S-80 上傳備審直接顯示｜程式
@package_upload_bp.get("/student/package-uploads/<int:upload_id>/inline")
@role_required("student")
def student_inline(upload_id):
    return uploads.inline_pdf(_my_upload(upload_id))


# ┌ 下載上傳的備審
# │ 這是什麼：跟著主功能走的附屬網址；學生把自己上傳過的那一份原檔下載回來
# │ 網址：GET /student/package-uploads/<int:upload_id>
# │ 誰能用：學生（只能下載自己的）
# │ 讀寫的資料表：學習歷程產出（LearningProfileOutput）
# │ 主要規則在：app/services/internship_uploads.py 的 path_of()
# │ 現場要改的話：
# │   ・改判斷規則、檢查方式（收哪些檔、多大）→ 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改本函式開頭的身分檢查
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 S-81 下載上傳的備審｜程式
@package_upload_bp.get("/student/package-uploads/<int:upload_id>")
@role_required("student")
def student_file(upload_id):
    return _download(_my_upload(upload_id))


# ---------- 導師：只能看自己班學生的 ----------
def _teacher_upload(student_id, upload_id):
    from app.services.teacher_scope import can_view_student
    teacher = get_current_user()
    student = db.session.get(User, student_id)
    if not student or not can_view_student(teacher, student):
        # 沒有權限就擋下來，顯示「沒有權限」（403）
        abort(403)
    row = db.session.get(LearningProfileOutput, upload_id)
    if not uploads.is_upload(row) or row.student_id != student.id:
        abort(404)
    if not uploads.in_preferences(student.id, uploads.program_id_of(row)):
        abort(404)   # 學生已把這個校系移回收藏或拿掉：比照導師端其他備審功能，只看得到志願序裡的校系
    return teacher, student, row


# ┌ 看學生上傳的備審
# │ 這是什麼：使用者打開就會看到的頁面；導師在系統上看學生自己上傳的最後版本備審
# │ 網址：GET /teacher/students/<int:student_id>/package-uploads/<int:upload_id>/view
# │ 誰能用：導師（只限自己班的學生）
# │ 畫面檔：app/templates/internship_upload_view.html
# │ 讀寫的資料表：導師班級關係（ClassAdvisor）、學習歷程產出（LearningProfileOutput）、學生基本資料（StudentProfile）、使用者帳號（User）
# │ 主要規則在：app/services/package_uploads.py 的 preview()、app/services/teacher_scope.py 的 can_view_student()
# │ 現場要改的話：
# │   ・改判斷規則、檢查方式（收哪些檔、多大）→ 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改本函式開頭的身分檢查
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 T-26 看學生上傳的備審｜程式
@package_upload_bp.get("/teacher/students/<int:student_id>/package-uploads/<int:upload_id>/view")
@role_required("teacher")
def teacher_view(student_id, upload_id):
    teacher, student, row = _teacher_upload(student_id, upload_id)
    back = url_for("teacher.student_detail", student_id=student.id,
                   _anchor=f"teacher-target-{uploads.program_id_of(row)}" if uploads.program_id_of(row) else None)
    return _view(teacher, student, row, "工作台", back, f"{student.display_name} 的備審送審", "teacher", student_id=student.id)


# ┌ 學生上傳備審的單頁圖
# │ 這是什麼：跟著主功能走的附屬網址
# │ 網址：GET /teacher/students/<int:student_id>/package-uploads/<int:upload_id>/page/<int:number>
# │ 誰能用：導師（只限自己班的學生）
# │ 讀寫的資料表：導師班級關係（ClassAdvisor）、學習歷程產出（LearningProfileOutput）
# │ 主要規則在：app/services/internship_uploads.py 的 page_image_path()、app/services/teacher_scope.py 的 can_view_student()
# │ 現場要改的話：
# │   ・改判斷規則、檢查方式（收哪些檔、多大）→ 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改本函式開頭的身分檢查
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 T-27 學生上傳備審的單頁圖｜程式
@package_upload_bp.get("/teacher/students/<int:student_id>/package-uploads/<int:upload_id>/page/<int:number>")
@role_required("teacher")
def teacher_page(student_id, upload_id, number):
    return _page_image(_teacher_upload(student_id, upload_id)[2], number)


# ┌ 學生上傳備審直接顯示
# │ 這是什麼：跟著主功能走的附屬網址
# │ 網址：GET /teacher/students/<int:student_id>/package-uploads/<int:upload_id>/inline
# │ 誰能用：導師（只限自己班的學生）
# │ 讀寫的資料表：導師班級關係（ClassAdvisor）、學習歷程產出（LearningProfileOutput）
# │ 主要規則在：app/services/internship_uploads.py 的 inline_pdf()、app/services/teacher_scope.py 的 can_view_student()
# │ 現場要改的話：
# │   ・改判斷規則、檢查方式（收哪些檔、多大）→ 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改本函式開頭的身分檢查
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 T-28 學生上傳備審直接顯示｜程式
@package_upload_bp.get("/teacher/students/<int:student_id>/package-uploads/<int:upload_id>/inline")
@role_required("teacher")
def teacher_inline(student_id, upload_id):
    return uploads.inline_pdf(_teacher_upload(student_id, upload_id)[2])


# ┌ 下載學生上傳的備審
# │ 這是什麼：跟著主功能走的附屬網址；導師下載學生自己上傳的那一份原檔
# │ 網址：GET /teacher/students/<int:student_id>/package-uploads/<int:upload_id>
# │ 誰能用：導師（只限自己班的學生）
# │ 讀寫的資料表：導師班級關係（ClassAdvisor）、學習歷程產出（LearningProfileOutput）
# │ 主要規則在：app/services/internship_uploads.py 的 path_of()、app/services/teacher_scope.py 的 can_view_student()
# │ 現場要改的話：
# │   ・改判斷規則、檢查方式（收哪些檔、多大）→ 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改本函式開頭的身分檢查
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 T-29 下載學生上傳的備審｜程式
@package_upload_bp.get("/teacher/students/<int:student_id>/package-uploads/<int:upload_id>")
@role_required("teacher")
def teacher_file(student_id, upload_id):
    return _download(_teacher_upload(student_id, upload_id)[2])


# ---------- 科主任、副主任：比照現在能看學生自傳的規則；科助看不到 ----------
def _chief_upload(student_id, upload_id):
    from app.services import staff_roles
    user = get_current_user()
    if not staff_roles.is_chief(user):
        # 科助與其他行政人員不能看（2026-11-29 使用者決定：自傳與實習履歷只有科主任看得到；備審上傳比照）
        abort(403)
    student = db.session.get(User, student_id)
    if not student or student.role != "student" or not student.student_profile:
        abort(404)
    row = db.session.get(LearningProfileOutput, upload_id)
    if not uploads.is_upload(row) or row.student_id != student.id:
        abort(404)
    if not uploads.in_preferences(student.id, uploads.program_id_of(row)):
        abort(404)   # 和學生資料頁列出來的一致：只看得到志願序裡的校系
    return user, student, row


# ┌ 看學生上傳的備審（科主任）
# │ 這是什麼：使用者打開就會看到的頁面；科主任、副主任看學生自己上傳的最後版本備審；每次查看都留下操作紀錄
# │ 網址：GET /staff/students/<int:student_id>/package-uploads/<int:upload_id>/view
# │ 誰能用：科主任、副主任（科助不行）
# │ 畫面檔：app/templates/internship_upload_view.html
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、學習歷程產出（LearningProfileOutput）、使用者帳號（User）
# │ 主要規則在：app/services/package_uploads.py 的 preview()、app/services/staff_roles.py 的 is_chief()
# │ 現場要改的話：
# │   ・改判斷規則、檢查方式（收哪些檔、多大）→ 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改本函式開頭的身分檢查
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 F-31 看學生上傳的備審（科主任）｜程式
@package_upload_bp.get("/staff/students/<int:student_id>/package-uploads/<int:upload_id>/view")
@role_required("staff")
def staff_view(student_id, upload_id):
    user, student, row = _chief_upload(student_id, upload_id)
    audit_service.record(user, "staff.package_upload_view", "learning_profile_output", row.id,
                         {"student_id": student.id}, commit=True)
    back = url_for("staff.chief_student_detail", student_id=student.id, _anchor="package-uploads")
    return _view(user, student, row, "全年級學生", back, student.display_name, "staff", student_id=student.id)


# ┌ 學生上傳備審的單頁圖（科主任）
# │ 這是什麼：跟著主功能走的附屬網址
# │ 網址：GET /staff/students/<int:student_id>/package-uploads/<int:upload_id>/page/<int:number>
# │ 誰能用：科主任、副主任（科助不行）
# │ 讀寫的資料表：學習歷程產出（LearningProfileOutput）
# │ 主要規則在：app/services/internship_uploads.py 的 page_image_path()、app/services/staff_roles.py 的 is_chief()
# │ 現場要改的話：
# │   ・改判斷規則、檢查方式（收哪些檔、多大）→ 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改本函式開頭的身分檢查
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 F-32 學生上傳備審的單頁圖（科主任）｜程式
@package_upload_bp.get("/staff/students/<int:student_id>/package-uploads/<int:upload_id>/page/<int:number>")
@role_required("staff")
def staff_page(student_id, upload_id, number):
    return _page_image(_chief_upload(student_id, upload_id)[2], number)


# ┌ 學生上傳備審直接顯示（科主任）
# │ 這是什麼：跟著主功能走的附屬網址
# │ 網址：GET /staff/students/<int:student_id>/package-uploads/<int:upload_id>/inline
# │ 誰能用：科主任、副主任（科助不行）
# │ 讀寫的資料表：學習歷程產出（LearningProfileOutput）
# │ 主要規則在：app/services/internship_uploads.py 的 inline_pdf()、app/services/staff_roles.py 的 is_chief()
# │ 現場要改的話：
# │   ・改判斷規則、檢查方式（收哪些檔、多大）→ 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改本函式開頭的身分檢查
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 F-33 學生上傳備審直接顯示（科主任）｜程式
@package_upload_bp.get("/staff/students/<int:student_id>/package-uploads/<int:upload_id>/inline")
@role_required("staff")
def staff_inline(student_id, upload_id):
    return uploads.inline_pdf(_chief_upload(student_id, upload_id)[2])


# ┌ 下載學生上傳的備審（科主任）
# │ 這是什麼：跟著主功能走的附屬網址；下載會留下操作紀錄
# │ 網址：GET /staff/students/<int:student_id>/package-uploads/<int:upload_id>
# │ 誰能用：科主任、副主任（科助不行）
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、學習歷程產出（LearningProfileOutput）
# │ 主要規則在：app/services/internship_uploads.py 的 path_of()、app/services/staff_roles.py 的 is_chief()
# │ 現場要改的話：
# │   ・改判斷規則、檢查方式（收哪些檔、多大）→ 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改本函式開頭的身分檢查
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 F-34 下載學生上傳的備審（科主任）｜程式
@package_upload_bp.get("/staff/students/<int:student_id>/package-uploads/<int:upload_id>")
@role_required("staff")
def staff_file(student_id, upload_id):
    user, student, row = _chief_upload(student_id, upload_id)
    audit_service.record(user, "staff.package_upload_download", "learning_profile_output", row.id,
                         {"student_id": student.id}, commit=True)
    return _download(row)
