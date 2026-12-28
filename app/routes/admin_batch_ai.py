
# 【這個檔案有哪些功能】報告時在 Antigravity 按 Ctrl+Shift+F 搜尋編號（例如 S-06）就能找到畫面、程式、資料表三層。
#   A-19 批次新增學生（/admin/accounts/batch-students）
#   A-20 批次新增範例 CSV（/admin/accounts/batch-students/sample.csv）
#   A-21 批次新增範例 Excel（/admin/accounts/batch-students/sample.xlsx）
#   A-22 AI 執行紀錄與額度（/admin/ai-runs）
#   A-23 AI 執行紀錄匯出 CSV（/admin/ai-runs.csv）
#   A-24 AI 執行紀錄明細（/admin/ai-runs/<kind>/<int:run_id>）
# 每個函式上方都有「┌ … 現場要改的話」說明：先看那段，再照著改。
# 管理員：批次新增學生、AI 執行紀錄（2026-11-24）。掛在 admin_bp 上，網址都在 /admin 底下。
import csv
import io

from flask import Response, abort, flash, render_template, request
from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.routes.admin import admin_bp
from app.routes.main import get_current_user, role_required
from app.services import ai_run_log, audit_service, filter_guard, sheet_safe, student_batch_import as batch


def _batch_page(**context):
    return render_template("admin_student_batch.html", user=get_current_user(), columns=batch.COLUMNS,
                           required=batch.REQUIRED, **context)


# ┌ 批次新增學生
# │ 這是什麼：使用者打開就會看到的頁面
# │ 網址：GET /admin/accounts/batch-students
# │ 誰能用：系統管理員（看上面的 @role_required）
# │ 畫面檔：app/templates/admin_student_batch.html
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/admin_student_batch.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 A-19 批次新增學生｜程式
@admin_bp.get("/admin/accounts/batch-students")
@role_required("admin")
def student_batch_page():
    return _batch_page(stage="upload")


# ┌ 批次新增範例 CSV
# │ 這是什麼：跟著主功能走的附屬網址（下載、授權回來、進度查詢或看原檔）
# │ 網址：GET /admin/accounts/batch-students/sample.csv
# │ 誰能用：系統管理員（看上面的 @role_required）
# │ 主要規則在：app/services/student_batch_import.py 的 sample_csv()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 A-20 批次新增範例 CSV｜程式
@admin_bp.get("/admin/accounts/batch-students/sample.csv")
@role_required("admin")
def student_batch_sample_csv():
    return Response(batch.sample_csv(), mimetype="text/csv; charset=utf-8",
                    headers={"Content-Disposition": "attachment; filename=student-batch-sample.csv"})


# ┌ 批次新增範例 Excel
# │ 這是什麼：跟著主功能走的附屬網址（下載、授權回來、進度查詢或看原檔）
# │ 網址：GET /admin/accounts/batch-students/sample.xlsx
# │ 誰能用：系統管理員（看上面的 @role_required）
# │ 主要規則在：app/services/student_batch_import.py 的 sample_xlsx()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 A-21 批次新增範例 Excel｜程式
@admin_bp.get("/admin/accounts/batch-students/sample.xlsx")
@role_required("admin")
def student_batch_sample_xlsx():
    return Response(batch.sample_xlsx(),
                    mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": "attachment; filename=student-batch-sample.xlsx"})


# ┌ 送出動作：只讀檔、檢查、存暫存檔；不建立任何帳號。（屬於「批次新增範例 CSV」頁面上的按鈕或表單；函式名 student_batch_preview）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /admin/accounts/batch-students/preview
# │ 誰能用：系統管理員（看上面的 @role_required）
# │ 畫面檔：app/templates/admin_student_batch.html
# │ 讀寫的資料表：學生基本資料（StudentProfile）、使用者帳號（User）
# │ 主要規則在：app/services/student_batch_import.py 的 error_tally()、app/services/student_batch_import.py 的 read_rows()、app/services/student_batch_import.py 的 read_text()、app/services/student_batch_import.py 的 save_preview()、app/services/student_batch_import.py 的 validate()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/admin_student_batch.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 A-20 批次新增範例 CSV｜程式（送出動作）
@admin_bp.post("/admin/accounts/batch-students/preview")
@role_required("admin")
def student_batch_preview():
    """只讀檔、檢查、存暫存檔；不建立任何帳號。"""
    upload = request.files.get("file")
    pasted = request.form.get("rows_text", "")
    if (upload is None or not upload.filename) and not pasted.strip():
        return _batch_page(stage="upload", error="請選一個 .csv 或 .xlsx 檔，或直接貼上名單。"), 400
    try:  # 檔名只用來判斷副檔名，不存檔；2026-11-28 起也可以直接貼上
        rows = batch.validate(batch.read_text(pasted) if pasted.strip()
                              else batch.read_rows(upload.filename, upload.read()))
    except batch.BatchFileError as error:
        return _batch_page(stage="upload", error=str(error)), 400
    good = [row for row in rows if not row["errors"]]
    token = batch.save_preview(get_current_user().id, rows) if good else None
    return _batch_page(stage="preview", rows=rows, good=len(good), bad=len(rows) - len(good), token=token,
                       tally=batch.error_tally(rows))


# ┌ 送出動作：按下「確認」類按鈕後的處理（屬於「批次新增範例 CSV」頁面上的按鈕或表單；函式名 student_batch_confirm）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /admin/accounts/batch-students/confirm
# │ 誰能用：系統管理員（看上面的 @role_required）
# │ 畫面檔：app/templates/admin_student_batch.html
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、學生基本資料（StudentProfile）、使用者帳號（User）
# │ 主要規則在：app/services/student_batch_import.py 的 create_students()、app/services/student_batch_import.py 的 discard_preview()、app/services/student_batch_import.py 的 error_tally()、app/services/student_batch_import.py 的 load_preview()、app/services/student_batch_import.py 的 validate()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/admin_student_batch.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 A-20 批次新增範例 CSV｜程式（送出動作）
@admin_bp.post("/admin/accounts/batch-students/confirm")
@role_required("admin")
def student_batch_confirm():
    token = request.form.get("token", "")
    rows = batch.load_preview(get_current_user().id, token)
    if rows is None:
        return _batch_page(stage="upload", error="這份預覽已經用過、過期或不是你建立的，請重新上傳檔案。"), 400
    try:
        created, skipped = batch.create_students(get_current_user(), rows, request.form.get("password", ""))
    except ValueError as error:
        db.session.rollback()
        checked = batch.validate(rows)
        good = [row for row in checked if not row["errors"]]
        return _batch_page(stage="preview", rows=checked, good=len(good), bad=len(checked) - len(good),
                           token=token, error=str(error), tally=batch.error_tally(checked)), 400
    except IntegrityError:
        # 12-02 深度測試：確認連按兩次，兩個請求同時檢查都說可以建立，第二個寫入撞到同一個學號，原本整頁 500
        db.session.rollback()
        return _batch_page(stage="upload", error="這份名單剛剛已經建立過了（可能按了兩次），請到帳號管理搜尋學號確認。"), 409
    # 到這一行才真的存進資料庫（前面都只是準備）
    db.session.commit()
    batch.discard_preview(token)
    return _batch_page(stage="done", created=created, skipped=skipped)


def _ai_runs_context():
    start, end, range_key, notice = ai_run_log.parse_range(request.args)
    sections = ai_run_log.summary(start, end)
    return start, end, range_key, notice, sections


# ┌ AI 執行紀錄與額度
# │ 這是什麼：使用者打開就會看到的頁面
# │ 網址：GET /admin/ai-runs
# │ 誰能用：系統管理員（看上面的 @role_required）
# │ 畫面檔：app/templates/admin_ai_runs.html
# │ 讀寫的資料表：AI 每日用量（AiDailyUsage）
# │ 主要規則在：app/services/ai_run_log.py 的 cost_assumptions()、app/services/ai_run_log.py 的 cost_by_model()、app/services/ai_run_log.py 的 daily_series()、app/services/ai_run_log.py 的 demo_what_if()、app/services/ai_run_log.py 的 filter_runs()、app/services/ai_run_log.py 的 insights()……
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/admin_ai_runs.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 A-22 AI 執行紀錄與額度｜程式
@admin_bp.get("/admin/ai-runs")
@role_required("admin")
def ai_runs_page():
    start, end, range_key, notice, sections = _ai_runs_context()
    feature = request.args.get("feature") if request.args.get("feature") in ai_run_log.FEATURE_LABEL else None
    result = request.args.get("result") if request.args.get("result") in ai_run_log.RESULT_LABEL else None
    # 12-02 篩選連動：期間→功能→結果。功能只列這段期間有執行的；結果的件數只算所選功能（原本算全部功能，
    # 選了「文件辨識」還顯示「失敗 5」，點下去 0 筆）。網址帶了不成立的組合就改回全部並說明。
    period = f"{start.strftime('%m-%d')}～{end.strftime('%m-%d')}"
    by_feature_all = {s["key"]: s["total"] for s in sections}
    kept, note = filter_guard.reconcile(feature, {k for k, n in by_feature_all.items() if n}, label="功能", parent_text=period)
    if note:
        # 畫面上方跳出的提示訊息：要改字就改引號裡的中文
        flash(note.replace(f"「{feature}」", f"「{ai_run_log.FEATURE_LABEL[feature]}」"), "warning")
    feature = kept or None
    in_feature = ai_run_log.filter_runs(sections, feature)
    by_result = {key: sum(1 for r in in_feature if r["result"] == key) for key in ai_run_log.RESULT_LABEL}
    kept, note = filter_guard.reconcile(result, {k for k, n in by_result.items() if n}, label="結果",
                                        parent_text=f"{period}的{ai_run_log.FEATURE_LABEL[feature]}" if feature else period)
    if note:
        flash(note.replace(f"「{result}」", f"「{ai_run_log.RESULT_LABEL[result].split('，')[0]}」"), "warning")
    result = kept or None
    in_result = ai_run_log.filter_runs(sections, None, result)
    by_feature = {sec["key"]: sum(1 for r in sec["runs"] if not result or r["result"] == result) for sec in sections}
    rows = ai_run_log.filter_runs(sections, feature, result)
    page = max(request.args.get("page", 1, type=int) or 1, 1)
    pages = max((len(rows) + ai_run_log.PAGE_SIZE - 1) // ai_run_log.PAGE_SIZE, 1)
    page = min(page, pages)
    # 第一屏的摘要：今天用了幾次、失敗幾次（今天不一定在所選期間內，所以另外算）
    today_runs = ai_run_log.filter_runs(ai_run_log.summary(ai_run_log.today(), ai_run_log.today()))
    # 顯示畫面：app/templates/admin_ai_runs.html
    return render_template(
        "admin_ai_runs.html", user=get_current_user(), sections=sections, insights=ai_run_log.insights(sections),
        start=start, end=end, range_key=range_key, notice=notice, today=ai_run_log.today(),
        trend=ai_run_log.daily_series(sections, start, end), totals=ai_run_log.totals(sections),
        assumptions=ai_run_log.cost_assumptions(), quota=ai_run_log.quota_summary(),
        model_costs=ai_run_log.cost_by_model(sections), what_if=ai_run_log.what_if(sections),
        demo_what_if=ai_run_log.demo_what_if(), demo_scenario=ai_run_log.DEMO_SCENARIO,
        today_total=len(today_runs), today_failed=sum(1 for run in today_runs if run["result"] == "failed"),
        feature=feature, result=result, rows=rows[(page - 1) * ai_run_log.PAGE_SIZE:page * ai_run_log.PAGE_SIZE],
        row_total=len(rows), page=page, pages=pages, by_feature=by_feature, by_result=by_result, all_count=len(in_result), feature_total=len(in_feature),
        period_failed=sum(1 for sec in sections for r in sec["runs"] if r["result"] == "failed"),
        feature_labels=ai_run_log.FEATURE_LABEL, result_labels=ai_run_log.RESULT_LABEL,
        query={"range": range_key if range_key != "custom" else None,
               "start": start.isoformat() if range_key == "custom" else None,
               "end": end.isoformat() if range_key == "custom" else None},
    )


# ┌ AI 執行紀錄匯出 CSV
# │ 這是什麼：跟著主功能走的附屬網址（下載、授權回來、進度查詢或看原檔）；匯出目前區間的每一次執行（已遮蔽姓名與學號），並記操作紀錄。
# │ 網址：GET /admin/ai-runs.csv
# │ 誰能用：系統管理員（看上面的 @role_required）
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）
# │ 主要規則在：app/services/ai_run_log.py 的 csv_rows()、app/services/ai_run_log.py 的 parse_range()、app/services/ai_run_log.py 的 summary()、app/services/audit_service.py 的 record()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 A-23 AI 執行紀錄匯出 CSV｜程式
@admin_bp.get("/admin/ai-runs.csv")
@role_required("admin")
def ai_runs_csv():
    """匯出目前區間的每一次執行（已遮蔽姓名與學號），並記操作紀錄。"""
    start, end, _range_key, _notice, sections = _ai_runs_context()
    rows = ai_run_log.csv_rows(sections)
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(ai_run_log.CSV_HEADER)
    writer.writerows(sheet_safe.safe_row(row) for row in rows)  # F023：開頭是 = 的字不當公式
    audit_service.record(get_current_user(), "ai_runs.export", detail={"rows": len(rows), "start": start.isoformat(),
                                                                         "end": end.isoformat()}, commit=True)
    return Response("﻿" + out.getvalue(), mimetype="text/csv; charset=utf-8", headers={
        "Content-Disposition": f"attachment; filename=ai-runs-{start.isoformat()}-{end.isoformat()}.csv"})


# ┌ AI 執行紀錄明細
# │ 這是什麼：使用者打開就會看到的頁面
# │ 網址：GET /admin/ai-runs/<kind>/<int:run_id>
# │ 誰能用：系統管理員（看上面的 @role_required）
# │ 畫面檔：app/templates/admin_ai_run_detail.html
# │ 主要規則在：app/services/ai_run_log.py 的 find_run()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/admin_ai_run_detail.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 A-24 AI 執行紀錄明細｜程式
@admin_bp.get("/admin/ai-runs/<kind>/<int:run_id>")
@role_required("admin")
def ai_run_detail(kind, run_id):
    if kind not in ai_run_log.FEATURE_LABEL:
        # 找不到這筆資料，顯示「找不到」（404）
        abort(404)
    run = ai_run_log.find_run(kind, run_id)
    if run is None:
        abort(404)
    # 顯示畫面：app/templates/admin_ai_run_detail.html
    return render_template("admin_ai_run_detail.html", user=get_current_user(), run=run,
                           feature_label=ai_run_log.FEATURE_LABEL[kind], result_labels=ai_run_log.RESULT_LABEL)
