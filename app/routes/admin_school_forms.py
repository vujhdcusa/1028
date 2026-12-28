"""核准附錄表件：一所學校一列，看空白表、按核准（2026-12-28 使用者：「系統管理員我找不到這個按鈕」）。"""

# 【這個檔案有哪些功能】報告時在 Antigravity 按 Ctrl+Shift+F 搜尋編號就能找到畫面、程式、資料表三層。
#   A-06 二技升學校系（/admin/school-forms：核准附錄表件）
# 掛在 admin_bp 上，網址在 /admin 底下。
from flask import abort, redirect, render_template, request, url_for

from app.extensions import db
from app.models import AdmissionProgram, AdmissionRequiredForm
from app.routes.admin import admin_bp
from app.routes.main import get_current_user, role_required
from app.services import audit_service

DONE = {"confirm": "已核准", "reject": "已退回", "undo": "已收回核准"}


def _years(status=None):
    """有表件的學年度，新的在前；status 有給就只算那種狀態。"""
    query = db.session.query(AdmissionProgram.admission_year).select_from(AdmissionRequiredForm).join(AdmissionRequiredForm.program)
    if status:
        query = query.filter(AdmissionRequiredForm.status == status)
    return [year for (year,) in query.distinct().order_by(AdmissionProgram.admission_year.desc())]


# ┌ 核准附錄表件
# │ 這是什麼：各校簡章附錄的指定表件，一所學校一列；直接看空白表，沒問題就按「核准」，學生才看得到
# │ 網址：GET /admin/school-forms；誰能用：系統管理員
# │ 畫面檔：app/templates/admin_school_forms.html
# │ 讀寫的資料表：簡章指定表件（AdmissionRequiredForm）、招生規則版本（AdmissionProgram）
# │ 主要規則在：app/services/admission_channel_agents.py 的 forms_by_school()
# 功能 A-06 二技升學校系｜程式
@admin_bp.get("/admin/school-forms")
@role_required("admin")
def school_forms():
    from app.services import admission_channel_agents as channel_agents
    years = _years()
    year = request.args.get("year", type=int)
    if year not in years:       # 沒指定：先開還有表件等核准的那一年，不然會看不到「核准」按鈕
        year = next(iter(_years("pending") or years), None)
    # 已經開放給學生的學校排最前面：這些一核准學生就看得到
    groups = sorted(channel_agents.forms_by_school(year), key=lambda g: (not g["pending"], not g["open"], g["school"])) if year else []
    # 顯示畫面：app/templates/admin_school_forms.html
    return render_template("admin_school_forms.html", user=get_current_user(), groups=groups, year=year, years=years,
                           schools=len({group["school"] for group in groups}), message=request.args.get("message"))


# ┌ 送出動作：核准、退回、收回核准一所學校的表件（屬於「核准附錄表件」頁）
# │ 網址：POST /admin/school-forms/<action>；誰能用：系統管理員
# │ 規則：退回只動還沒核准的，並記下表名，Agent 下次重查不會再加回來；每次都寫操作紀錄。
# 功能 A-06 二技升學校系｜程式（送出動作）
@admin_bp.post("/admin/school-forms/<action>")
@role_required("admin")
def school_forms_decide(action):
    from app.services.admission_forms_agent import channel_of
    year, school, channel = request.form.get("year", type=int), (request.form.get("school") or "").strip(), request.form.get("channel")
    if action not in DONE or not year or not school:
        abort(404)
    wanted = "confirmed" if action == "undo" else "pending"
    rows = [row for row in AdmissionRequiredForm.query.join(AdmissionRequiredForm.program).filter(
                AdmissionProgram.admission_year == year, AdmissionProgram.school_name == school,
                AdmissionRequiredForm.status == wanted) if channel_of(row.program) == channel]
    labels, visible = {}, sum(row.program.status == "published" for row in rows)
    for row in rows:
        labels.setdefault(row.program, []).append(row.label)
        if action == "reject":
            row.program.required_form_rows.remove(row)
        else:
            row.status = "confirmed" if action == "confirm" else "pending"
    for program, names in labels.items():
        audit_service.record(get_current_user(), f"program.required_forms.{action}", "admission_program", program.id, detail={"labels": names})
    db.session.commit()
    message = f"{DONE[action]} {school} 的 {len(rows)} 筆表件。" if rows else f"{school} 沒有要處理的表件，可能剛才已經處理過。"
    if action == "confirm" and rows:
        message += ("學生現在看得到。" if visible == len(rows) else
                    f"其中 {visible} 筆學生現在看得到，其他的要等校系也開放。" if visible else "這些校系還沒開放，要先開放校系，學生才看得到。")
    return redirect(url_for("admin.school_forms", year=year, message=message))
