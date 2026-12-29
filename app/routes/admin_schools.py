"""管理員維護學校名錄（2026-11-13）：學生端「依地區找學校」的地圖、地區按鈕與學校卡片都讀這裡的資料。

維護方式：
1. 逐筆改：每所學校的地區、縣市、座標、官網、招生網站；每個科系的介紹網址。
2. 整批改：匯出 CSV（Excel 打得開）→ 改好 → 匯入；同名學校會更新，不會刪除沒列到的學校。
3. 檢查連結：一次檢查所有網址，失效的列出來。
4. 載入預設資料：第一次用或資料亂掉時，匯入專案附的預設資料（2026-11-13 查過的版本）。
"""

# 【這個檔案有哪些功能】報告時在 Antigravity 按 Ctrl+Shift+F 搜尋編號（例如 S-06）就能找到畫面、程式、資料表三層。
#   A-26 升學學校與地圖（/admin/schools）
#   A-27 學校資料匯出 CSV（/admin/schools/export/<kind>.csv）
# 每個函式上方都有「┌ … 現場要改的話」說明：先看那段，再照著改。
from flask import Blueprint, Response, abort, flash, redirect, render_template, request, url_for

from app.extensions import db
from app.models import AdmissionProgram, AuditLog, School, SchoolDepartmentLink
from app.routes.main import get_current_user, role_required
from app.services import audit_service, school_directory as directory

admin_schools_bp = Blueprint("admin_schools", __name__)
MAX_CSV_BYTES = 512 * 1024


def _render(problems=None, checked=None, error=None, status=200):
    schools = School.query.order_by(School.region, School.name).all()
    known = {directory.canonical_name(s.name) for s in schools}
    # 簡章用法人全名的學校先換成一般校名再比對（2026-11-26）
    program_pairs = sorted({(directory.canonical_name(p.school_name), p.department_name)
                            for p in AdmissionProgram.query.all()})
    missing_schools = sorted({name for name, _ in program_pairs if name not in known})
    linked = {(directory.canonical_name(link.school.name), link.department_name)
              for link in SchoolDepartmentLink.query.all()}
    missing_departments = [pair for pair in program_pairs if pair[0] in known and pair not in linked]
    # 12-02 篩選連動：地區→縣市。選項只列有學校的（附所數），縣市記下屬於哪個地區；網址帶了不在該地區的縣市就改回全部並說明
    from collections import Counter
    from app.services import filter_guard
    region_n = Counter(s.region for s in schools if s.region)
    city_n = Counter((s.region, s.city) for s in schools if s.city)
    region = request.args.get("region", "").strip()
    region, note = filter_guard.reconcile(region, set(region_n), label="地區")
    if note:
        flash(note, "warning")
    city = request.args.get("city", "").strip()
    city, note = filter_guard.reconcile(city, {c for (r, c) in city_n if not region or r == region}, label="縣市",
                                        parent_text=region)
    if note:
        flash(note, "warning")
    region_counts = [(name, region_n[name]) for name in directory.REGIONS if region_n[name]]
    city_options = [{"region": r, "city": c, "n": n} for (r, c), n in
                    sorted(city_n.items(), key=lambda item: (directory.REGIONS.index(item[0][0]) if item[0][0] in directory.REGIONS else 9, item[0][1]))]
    last = AuditLog.query.filter_by(action="school.check_links").order_by(AuditLog.id.desc()).first()
    checked_at, problem_count = (last.created_at if last else None), len(problems or [])
    if checked is None and last:
        detail = last.detail_json or {}
        checked, problems, problem_count = detail.get("checked", 0), detail.get("items") or [], detail.get("problems", 0)
    return render_template("admin_schools.html", user=get_current_user(), schools=schools, checked_at=checked_at,
                           problem_count=problem_count, regions=directory.REGIONS,
                           region_counts=region_counts, city_options=city_options, region=region, city=city,
                           q=request.args.get("q", "").strip()[:50],
                           missing_schools=missing_schools, missing_departments=missing_departments,
                           problems=problems, checked=checked, error=error), status


# 管理員由此維護提供給學生探索頁使用的學校資料。
# ┌ 升學學校與地圖
# │ 這是什麼：使用者打開就會看到的頁面
# │ 網址：GET /admin/schools
# │ 誰能用：系統管理員（看上面的 @role_required）
# │ 畫面檔：app/templates/admin_schools.html
# │ 讀寫的資料表：招生規則版本（AdmissionProgram）、學校（School）、學校系所連結（SchoolDepartmentLink）
# │ 主要規則在：app/services/filter_guard.py 的 reconcile()、app/services/school_directory.py 的 canonical_name()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/admin_schools.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 A-26 升學學校與地圖｜程式
@admin_schools_bp.get("/admin/schools")
@role_required("admin")
def schools_page():
    return _render()


# ┌ 送出動作：按下「更新」類按鈕後的處理（屬於「學校資料匯出 CSV」頁面上的按鈕或表單；函式名 school_update）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /admin/schools/<int:school_id>
# │ 誰能用：系統管理員（看上面的 @role_required）
# │ 畫面檔：app/templates/admin_schools.html
# │ 讀寫的資料表：招生規則版本（AdmissionProgram）、操作稽核紀錄（AuditLog）、學校（School）、學校系所連結（SchoolDepartmentLink）
# │ 主要規則在：app/services/audit_service.py 的 record()、app/services/filter_guard.py 的 reconcile()、app/services/school_directory.py 的 canonical_name()、app/services/school_directory.py 的 import_schools()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/admin_schools.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 A-27 學校資料匯出 CSV｜程式（送出動作）
@admin_schools_bp.post("/admin/schools/<int:school_id>")
@role_required("admin")
def school_update(school_id):
    school = db.session.get(School, school_id)
    if not school:
        # 找不到這筆資料，顯示「找不到」（404）
        abort(404)
    form = request.form
    row = {"學校": school.name, "地區": form.get("region", ""), "縣市": form.get("city", ""), "緯度": form.get("latitude", ""),
           "經度": form.get("longitude", ""), "官網": form.get("website_url", ""), "招生網站": form.get("admission_url", ""),
           "確認日期": form.get("checked_on", "")}
    try:  # 和匯入走同一套檢查，規則只寫一次
        directory.import_schools(",".join(directory.CSV_COLUMNS) + "\n" + _csv_line(row))
    except directory.ImportRejected as error:
        db.session.rollback()
        return _render(error=str(error).replace("第 2 列", school.name), status=400)
    audit_service.record(get_current_user(), "school.update", "school", school.id)
    # 到這一行才真的存進資料庫（前面都只是準備）
    db.session.commit()
    # 畫面上方跳出的提示訊息：要改字就改引號裡的中文
    flash(f"已儲存「{school.name}」。")
    return redirect(url_for("admin_schools.schools_page") + f"#school-{school.id}")


# ┌ 送出動作：按下「新增」類按鈕後的處理（屬於「學校資料匯出 CSV」頁面上的按鈕或表單；函式名 school_create）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /admin/schools/new
# │ 誰能用：系統管理員（看上面的 @role_required）
# │ 畫面檔：app/templates/admin_schools.html
# │ 讀寫的資料表：招生規則版本（AdmissionProgram）、操作稽核紀錄（AuditLog）、學校（School）、學校系所連結（SchoolDepartmentLink）
# │ 主要規則在：app/services/audit_service.py 的 record()、app/services/filter_guard.py 的 reconcile()、app/services/school_directory.py 的 canonical_name()、app/services/school_directory.py 的 import_schools()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/admin_schools.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 A-27 學校資料匯出 CSV｜程式（送出動作）
@admin_schools_bp.post("/admin/schools/new")
@role_required("admin")
def school_create():
    name = request.form.get("name", "").strip()[:100]
    if not name:
        return _render(error="請填學校名稱（要和簡章上的校名一樣）。", status=400)
    if School.query.filter_by(name=name).first():  # 12-02 深度測試：原本直接蓋掉既有學校的座標與官網，還說「已新增」
        return _render(error=f"已經有「{name}」了，請在下面的學校清單直接修改。", status=400)
    row = {"學校": name, "地區": request.form.get("region", ""), "縣市": request.form.get("city", ""),
           "緯度": request.form.get("latitude", ""), "經度": request.form.get("longitude", ""),
           "官網": request.form.get("website_url", ""), "招生網站": request.form.get("admission_url", ""), "確認日期": ""}
    try:
        directory.import_schools(",".join(directory.CSV_COLUMNS) + "\n" + _csv_line(row))
    except directory.ImportRejected as error:
        db.session.rollback()
        return _render(error=str(error).replace("第 2 列", name), status=400)
    audit_service.record(get_current_user(), "school.create", "school", School.query.filter_by(name=name).one().id)
    # 到這一行才真的存進資料庫（前面都只是準備）
    db.session.commit()
    # 畫面上方跳出的提示訊息：要改字就改引號裡的中文
    flash(f"已新增「{name}」。")
    # 處理完跳到「升學學校與地圖」（A-26）
    return redirect(url_for("admin_schools.schools_page"))


# ┌ 送出動作：按下「儲存」類按鈕後的處理（屬於「學校資料匯出 CSV」頁面上的按鈕或表單；函式名 department_save）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /admin/schools/<int:school_id>/departments
# │ 誰能用：系統管理員（看上面的 @role_required）
# │ 畫面檔：app/templates/admin_schools.html
# │ 讀寫的資料表：招生規則版本（AdmissionProgram）、操作稽核紀錄（AuditLog）、學校（School）、學校系所連結（SchoolDepartmentLink）
# │ 主要規則在：app/services/audit_service.py 的 record()、app/services/filter_guard.py 的 reconcile()、app/services/school_directory.py 的 canonical_name()、app/services/school_directory.py 的 import_department_links()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/admin_schools.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 A-27 學校資料匯出 CSV｜程式（送出動作）
@admin_schools_bp.post("/admin/schools/<int:school_id>/departments")
@role_required("admin")
def department_save(school_id):
    school = db.session.get(School, school_id)
    if not school:
        # 找不到這筆資料，顯示「找不到」（404）
        abort(404)
    department = request.form.get("department_name", "").strip()[:100]
    if not department:
        return _render(error="請填科系名稱（要和簡章上的寫法一樣）。", status=400)
    text = "學校,科系,網址\n" + _csv_line({"學校": school.name, "科系": department, "網址": request.form.get("url", "")})
    try:
        directory.import_department_links(text)
    except directory.ImportRejected as error:
        db.session.rollback()
        return _render(error=str(error).replace("第 2 列", f"{school.name}{department}"), status=400)
    audit_service.record(get_current_user(), "school.department_link", "school", school.id, detail={"department": department})
    # 到這一行才真的存進資料庫（前面都只是準備）
    db.session.commit()
    # 畫面上方跳出的提示訊息：要改字就改引號裡的中文
    flash(f"已更新「{school.name}{department}」的科系網址。" if request.form.get("url", "").strip() else f"已移除「{department}」的科系網址。")
    return redirect(url_for("admin_schools.schools_page") + f"#school-{school.id}")


# ┌ 學校資料匯出 CSV
# │ 這是什麼：跟著主功能走的附屬網址（下載、授權回來、進度查詢或看原檔）
# │ 網址：GET /admin/schools/export/<kind>.csv
# │ 誰能用：系統管理員（看上面的 @role_required）
# │ 讀寫的資料表：學校（School）、學校系所連結（SchoolDepartmentLink）
# │ 主要規則在：app/services/school_directory.py 的 export_department_links()、app/services/school_directory.py 的 export_schools()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 A-27 學校資料匯出 CSV｜程式
@admin_schools_bp.get("/admin/schools/export/<kind>.csv")
@role_required("admin")
def export(kind):
    if kind not in ("schools", "departments"):
        # 找不到這筆資料，顯示「找不到」（404）
        abort(404)
    text = directory.export_schools() if kind == "schools" else directory.export_department_links()
    name = "schools.csv" if kind == "schools" else "school_department_links.csv"
    return Response(text.encode("utf-8"), mimetype="text/csv",
                    headers={"Content-Disposition": f"attachment; filename={name}"})


# ┌ 送出動作：按下「匯入」類按鈕後的處理（屬於「學校資料匯出 CSV」頁面上的按鈕或表單；函式名 import_csv）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /admin/schools/import
# │ 誰能用：系統管理員（看上面的 @role_required）
# │ 畫面檔：app/templates/admin_schools.html
# │ 讀寫的資料表：招生規則版本（AdmissionProgram）、操作稽核紀錄（AuditLog）、學校（School）、學校系所連結（SchoolDepartmentLink）
# │ 主要規則在：app/services/audit_service.py 的 record()、app/services/filter_guard.py 的 reconcile()、app/services/school_directory.py 的 canonical_name()、app/services/school_directory.py 的 import_department_links()、app/services/school_directory.py 的 import_schools()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/admin_schools.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 A-27 學校資料匯出 CSV｜程式（送出動作）
@admin_schools_bp.post("/admin/schools/import")
@role_required("admin")
def import_csv():
    uploaded = request.files.get("file")
    kind = request.form.get("kind")
    if kind not in ("schools", "departments") or not uploaded or not uploaded.filename:
        return _render(error="請選擇要匯入的種類和 CSV 檔。", status=400)
    data = uploaded.read(MAX_CSV_BYTES + 1)
    if len(data) > MAX_CSV_BYTES:
        return _render(error="檔案太大（上限 512 KB）。", status=400)
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            text = data.decode("cp950")  # Excel 另存成「CSV（逗號分隔）」時常是 Big5
        except UnicodeDecodeError:
            return _render(error="看不懂檔案的文字編碼，請用 Excel 另存成「CSV UTF-8（逗號分隔）」。", status=400)
    try:
        if kind == "schools":
            added, updated = directory.import_schools(text)
            message = f"已匯入學校：新增 {added} 所、更新 {updated} 所。"
        else:
            message = f"已匯入科系網址 {directory.import_department_links(text)} 筆。"
    except directory.ImportRejected as error:
        db.session.rollback()
        return _render(error=f"沒有匯入任何資料：{error}", status=400)
    audit_service.record(get_current_user(), "school.import", detail={"kind": kind})
    # 到這一行才真的存進資料庫（前面都只是準備）
    db.session.commit()
    # 畫面上方跳出的提示訊息：要改字就改引號裡的中文
    flash(message)
    # 處理完跳到「升學學校與地圖」（A-26）
    return redirect(url_for("admin_schools.schools_page"))


# ┌ 送出動作：處理頁面送出的資料（屬於「學校資料匯出 CSV」頁面上的按鈕或表單；函式名 load_defaults）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /admin/schools/defaults
# │ 誰能用：系統管理員（看上面的 @role_required）
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、學校（School）、學校系所連結（SchoolDepartmentLink）
# │ 主要規則在：app/services/audit_service.py 的 record()、app/services/school_directory.py 的 import_defaults()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 A-27 學校資料匯出 CSV｜程式（送出動作）
@admin_schools_bp.post("/admin/schools/defaults")
@role_required("admin")
def load_defaults():
    added, updated, links = directory.import_defaults()
    audit_service.record(get_current_user(), "school.import", detail={"kind": "defaults"})
    # 到這一行才真的存進資料庫（前面都只是準備）
    db.session.commit()
    # 畫面上方跳出的提示訊息：要改字就改引號裡的中文
    flash(f"已載入預設資料：新增 {added} 所、更新 {updated} 所學校，科系網址 {links} 筆。")
    # 處理完跳到「升學學校與地圖」（A-26）
    return redirect(url_for("admin_schools.schools_page"))


# ┌ 送出動作：處理頁面送出的資料（屬於「學校資料匯出 CSV」頁面上的按鈕或表單；函式名 check_links）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /admin/schools/check-links
# │ 誰能用：系統管理員（看上面的 @role_required）
# │ 畫面檔：app/templates/admin_schools.html
# │ 讀寫的資料表：招生規則版本（AdmissionProgram）、操作稽核紀錄（AuditLog）、學校（School）、學校系所連結（SchoolDepartmentLink）
# │ 主要規則在：app/services/audit_service.py 的 record()、app/services/filter_guard.py 的 reconcile()、app/services/school_directory.py 的 canonical_name()、app/services/school_directory.py 的 check_links()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/admin_schools.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 A-27 學校資料匯出 CSV｜程式（送出動作）
@admin_schools_bp.post("/admin/schools/check-links")
@role_required("admin")
def check_links():
    problems, checked = directory.check_links()
    # 12-24 回報 F-348：有問題的清單一起記，之後打開頁面還看得到最近一次的結果
    audit_service.record(get_current_user(), "school.check_links",
                         detail={"checked": checked, "problems": len(problems), "items": [list(item) for item in problems]})
    # 到這一行才真的存進資料庫（前面都只是準備）
    db.session.commit()
    return _render(problems=problems, checked=checked)


def _csv_line(row):
    import csv
    import io
    out = io.StringIO()
    csv.writer(out).writerow(list(row.values()))
    return out.getvalue()
