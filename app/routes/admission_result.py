"""放榜結果（2026-12-27 使用者：選完學校之後沒有地方記有沒有上榜；導師、科主任要能改最終結果，也要有統計）。"""
# 【這個檔案有哪些功能】報告時在 Antigravity 按 Ctrl+Shift+F 搜尋編號就能找到畫面、程式、資料表。
#   S-63 放榜結果（/student/admission-results）
#   T-25 學生放榜結果（/teacher/students/<int:student_id>/admission-results）、班級升學統計（/teacher/admission-results）
#   F-30 學生放榜結果（/staff/students/<int:student_id>/admission-results）、全科升學統計（/staff/admission-results）
import csv
import io
from datetime import date
from urllib.parse import quote

from flask import Blueprint, Response, abort, redirect, render_template, request, url_for

from app.extensions import db
from app.models import StudentAdmissionResult, StudentOutcome, User
from app.routes.main import get_current_user, role_required
from app.services import admission_results as service
from app.services import assistant_permissions, audit_service, once_message, sheet_safe, staff_roles, teacher_scope

admission_result_bp = Blueprint("admission_result", __name__)


def _student_or_404(student_id):
    student = db.session.get(User, student_id)
    if student is None or student.role != "student":
        abort(404)
    return student


def _one(user, student, endpoint, can_edit=True):
    """一位學生的放榜結果：看（GET）和存（POST）。學生、導師、科主任共用。"""
    values = {} if user.role == "student" else {"student_id": student.id}
    error, status = None, 200
    if request.method == "POST":
        if not can_edit:
            abort(403)
        error = service.save(student, request.form, user)
        if error is None:
            # 12-28 大測試 F-19：什麼都沒填、也沒改就按確定，不要說「存好了」
            touched = bool(db.session.new or db.session.deleted or any(db.session.is_modified(row) for row in db.session.dirty))
            audit_service.record(user, "admission_result.save", "student", student.id, detail={"by": user.role})
            db.session.commit()
            once_message.put("放榜結果存好了。" if touched else "沒有新的內容要存。")  # 12-28 F-22：訊息不放網址
            return redirect(url_for(endpoint, **values))
        db.session.rollback()
        status = 400
    elif user.role != "student":
        audit_service.record(user, "admission_result.view", "student", student.id, commit=True)
    # 顯示畫面：app/templates/admission_results.html
    return render_template("admission_results.html", user=user, student=student, view=service.page(student), error=error,
                           action=url_for(endpoint, **values), can_edit=can_edit, choices=StudentAdmissionResult.RESULTS,
                           kinds=StudentOutcome.KINDS, message=once_message.take(),
                           form=request.form if error else None), status   # 填錯時把剛剛填的帶回畫面，不用重打


# ┌ 頁面：放榜結果（學生）
# │ 網址：GET、POST /student/admission-results；誰能用：學生（只能填自己的）
# │ 畫面檔：app/templates/admission_results.html；規則在 app/services/admission_results.py 的 save()
# 功能 S-63 放榜結果｜程式
@admission_result_bp.route("/student/admission-results", methods=["GET", "POST"])
@role_required("student")
def results():
    user = get_current_user()
    return _one(user, user, "admission_result.results")


# ┌ 頁面：學生放榜結果（導師）
# │ 網址：GET、POST /teacher/students/<學生編號>/admission-results；誰能用：導師（只能看、改自己班的學生）
# 功能 T-25 學生放榜結果｜程式
@admission_result_bp.route("/teacher/students/<int:student_id>/admission-results", methods=["GET", "POST"])
@role_required("teacher")
def teacher_results(student_id):
    teacher = get_current_user()
    student = db.session.get(User, student_id)
    if student is None or student.role != "student" or not teacher_scope.can_view_student(teacher, student):
        abort(403, description=teacher_scope.NOT_YOUR_STUDENT)  # 12-28 大測試 T-09：和學生頁同一句
    return _one(teacher, student, "admission_result.teacher_results")


def _staff_viewer():
    user = get_current_user()
    if staff_roles.is_chief(user):
        return user, True
    if staff_roles.is_assistant(user) and assistant_permissions.allowed(user, "student_view"):
        return user, False      # 科助只能看，不能改
    assistant_permissions.deny(user, "student_view")


# ┌ 頁面：學生放榜結果（科主任可改；科助只能看）
# │ 網址：GET、POST /staff/students/<學生編號>/admission-results
# 功能 F-30 學生放榜結果｜程式
@admission_result_bp.route("/staff/students/<int:student_id>/admission-results", methods=["GET", "POST"])
@role_required("staff")
def staff_results(student_id):
    user, can_edit = _staff_viewer()
    return _one(user, _student_or_404(student_id), "admission_result.staff_results", can_edit)


def _stats_page(user, students, title, link, export, years=(), year=None):
    data = service.stats(students)
    if request.args.get("format") == "csv":
        audit_service.record(user, "admission_result.export", "student", None, detail={"rows": len(data["rows"])}, commit=True)
        out = io.StringIO()
        writer = csv.writer(out)
        writer.writerow(["班級", "學號", "姓名", "已回報幾所", "錄取幾所", "報到學校", "報到科系", "招生管道", "畢業後去向", "說明", "資料來源"])
        for row in data["rows"]:
            go, outcome = row["enrolled"], row["outcome"]
            profile = row["student"].student_profile
            # 12-28 大測試 F-18：延畢生不掛班，班級欄寫「延畢」不要留空
            class_name = row["class_name"] or ("延畢" if profile and profile.deferred_graduation else "")
            writer.writerow(sheet_safe.safe_row([class_name, row["student_no"], row["student"].display_name, row["reported"], row["got_in"],
                             go.school if go else "", go.department if go else "", service.channel_label(go) if go else "",
                             outcome.label if outcome else "", (outcome.note or "") if outcome else "",
                             "已核對" if row["checked"] else "學生自己回報" if row["reported"] else ""]))
        # 12-28 大測試 F-18：檔名帶中文、屆別與日期，兩屆下載下來不會互相蓋掉；導師端沒有屆別就只帶日期
        stamp = date.today().strftime("%Y%m%d")
        plain = f"admission-results-{year}-{stamp}.csv" if year else f"admission-results-{stamp}.csv"
        name = f"升學名冊_{year}學年度入學_{stamp}.csv" if year else f"升學名冊_{stamp}.csv"
        return Response("\ufeff" + out.getvalue(), mimetype="text/csv",
                        headers={"Content-Disposition": f"attachment; filename={plain}; filename*=UTF-8''{quote(name)}"})
    # 顯示畫面：app/templates/admission_results_stats.html
    return render_template("admission_results_stats.html", user=user, s=data, title=title, link=link, export=export,
                           years=years, year=year)


# ┌ 頁面：班級升學統計（導師）
# │ 網址：GET /teacher/admission-results（加 ?format=csv 下載名單）；只算自己班
# 功能 T-25 班級升學統計｜程式
@admission_result_bp.get("/teacher/admission-results")
@role_required("teacher")
def teacher_stats():
    teacher = get_current_user()
    return _stats_page(teacher, teacher_scope.students_for_teacher(teacher), "班級升學統計",
                       "admission_result.teacher_results", url_for("admission_result.teacher_stats", format="csv"))


# ┌ 頁面：全科升學統計（科主任；主任沒關掉「查看全年級學生」的科助也看得到）
# │ 網址：GET /staff/admission-results（?cohort=入學年度 換一屆看，已畢業的也在；加 ?format=csv 下載名單）
# 功能 F-30 全科升學統計｜程式
@admission_result_bp.get("/staff/admission-results")
@role_required("staff")
def staff_stats():
    user, _ = _staff_viewer()
    years, default = service.cohorts()
    year = request.args.get("cohort", type=int)
    year = year if year in years else default
    return _stats_page(user, service.cohort_students(year) if year else [], "全科升學統計", "admission_result.staff_results",
                       url_for("admission_result.staff_stats", format="csv", cohort=year), years, year)
