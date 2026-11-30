"""「這份 Excel 裡有什麼？」說明頁（2026-12-01 使用者：老師打開 Excel 不知道每欄是什麼）。

說明文字在 `app/services/excel_guide.py`，這裡只多算「用你自己的資料預覽前幾列」，
讓老師下載前就知道打開會長什麼樣子。預覽只讀資料、不留紀錄、不產生檔案。
"""
from flask import Blueprint, render_template

from app.routes.main import get_current_user, role_required
from app.services import excel_guide

excel_guide_bp = Blueprint("excel_guide", __name__)

PREVIEW_ROWS = 5


def _teacher_preview(user):
    from app.services import teacher_permissions
    from app.services.teacher_export import build_class_overview_rows
    from app.services.teacher_scope import students_for_teacher
    if not teacher_permissions.allowed(user, "class_export"):
        return None
    students = students_for_teacher(user)
    rows = build_class_overview_rows(students[:PREVIEW_ROWS])
    return {"caption": f"前 {len(rows)} 位學生預覽（共 {len(students)} 位）", "total": len(students), "header": [name for name, _ in excel_guide.TEACHER["sheets"][0]["columns"]],
            "rows": [[r["student_no"], r["display_name"], r["class_name"], r["target_programs_text"],
                      r["autobiography_status"], r["autobiography_words"], r["graduation_status"],
                      r["certificate_count"], r["pending"]] for r in rows]}


def _meeting_preview(user):
    from app.services import assistant_permissions, meeting_stats, staff_roles
    if not (staff_roles.is_chief(user) or staff_roles.is_assistant(user)):
        return None
    if not (assistant_permissions.allowed(user, "meeting_view") and assistant_permissions.allowed(user, "meeting_export")):
        return None
    data = meeting_stats.build(user)

    def pct(value):
        return "—" if value is None else f"{value:.1f}"
    rows = [*data["rows"][:PREVIEW_ROWS], data["total"]]
    preview = {"caption": f"前 {len(rows) - 1} 組＋合計預覽（共 {len(data['rows'])} 組）", "total": len(data["rows"]),
               # 第一欄在 Excel 裡是分組方式的名稱（預設按班級），預覽跟著一樣
               "header": [meeting_stats.GROUP_BY[data["group_by"]]]
                         + [name for name, _ in excel_guide.MEETING["sheets"][0]["columns"]][1:],
               "rows": [[r["label"], r["students"], r["grad_met"], pct(r["grad_rate"]), r["cert_have"], pct(r["cert_rate"]),
                         r["review_base"], r["review_done"], pct(r["review_rate"]), r["alerts"], pct(r["alert_rate"])]
                        for r in rows]}
    if data["include_absence"]:
        people = meeting_stats.members(user, "students")[:PREVIEW_ROWS]
        preview["roster_header"] = ["學號", "姓名", "班級", "年級", "畢業門檻", "已確認證照數", "目標校系", "備審", "預警原因"]
        preview["roster"] = [[m["student_no"], m["name"], m["class_name"], m["grade_label"], m["grad_label"], m["certs"],
                              m["targets"], m["review"], "、".join(m["reasons"]) or "—"] for m in people]
    return preview


@excel_guide_bp.get("/excel-guide")
@role_required("teacher", "staff", "admin")
def page():
    user = get_current_user()
    guides = excel_guide.guides_for(user)
    previews = {}
    if user.role == "teacher":
        previews["teacher"] = _teacher_preview(user)
    elif user.role == "staff":
        previews["meeting"] = _meeting_preview(user)
    return render_template("excel_guide.html", user=user, guides=guides, previews=previews,
                           rules=excel_guide.rules())
