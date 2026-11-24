# 管理員：批次新增學生、AI 執行紀錄（2026-11-24）。掛在 admin_bp 上，網址都在 /admin 底下。
from flask import Response, render_template, request

from app.extensions import db
from app.routes.admin import admin_bp
from app.routes.main import get_current_user, role_required
from app.services import ai_run_log, student_batch_import as batch


def _batch_page(**context):
    return render_template("admin_student_batch.html", user=get_current_user(), columns=batch.COLUMNS,
                           required=batch.REQUIRED, **context)


@admin_bp.get("/admin/accounts/batch-students")
@role_required("admin")
def student_batch_page():
    return _batch_page(stage="upload")


@admin_bp.get("/admin/accounts/batch-students/sample.csv")
@role_required("admin")
def student_batch_sample_csv():
    return Response(batch.sample_csv(), mimetype="text/csv; charset=utf-8",
                    headers={"Content-Disposition": "attachment; filename=student-batch-sample.csv"})


@admin_bp.get("/admin/accounts/batch-students/sample.xlsx")
@role_required("admin")
def student_batch_sample_xlsx():
    return Response(batch.sample_xlsx(),
                    mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": "attachment; filename=student-batch-sample.xlsx"})


@admin_bp.post("/admin/accounts/batch-students/preview")
@role_required("admin")
def student_batch_preview():
    """只讀檔、檢查、存暫存檔；不建立任何帳號。"""
    upload = request.files.get("file")
    if upload is None or not upload.filename:
        return _batch_page(stage="upload", error="請先選一個 .csv 或 .xlsx 檔。"), 400
    try:  # 檔名只用來判斷副檔名，不存檔
        rows = batch.validate(batch.read_rows(upload.filename, upload.read()))
    except batch.BatchFileError as error:
        return _batch_page(stage="upload", error=str(error)), 400
    good = [row for row in rows if not row["errors"]]
    token = batch.save_preview(get_current_user().id, rows) if good else None
    return _batch_page(stage="preview", rows=rows, good=len(good), bad=len(rows) - len(good), token=token,
                       tally=batch.error_tally(rows))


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
    db.session.commit()
    batch.discard_preview(token)
    return _batch_page(stage="done", created=created, skipped=skipped)


@admin_bp.get("/admin/ai-runs")
@role_required("admin")
def ai_runs_page():
    sections = ai_run_log.summary()
    return render_template("admin_ai_runs.html", user=get_current_user(), sections=sections,
                           insights=ai_run_log.insights(sections))
