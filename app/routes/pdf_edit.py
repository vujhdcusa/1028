"""上傳前調整 PDF 的兩個網址（2026-12-02）。只在記憶體裡處理，不存檔、不寫資料庫；要登入才能用。"""
import json

from flask import Blueprint, Response, jsonify, request

from app.routes.main import get_current_user
from app.services import input_guard, pdf_edit

pdf_edit_bp = Blueprint("pdf_edit", __name__)


def _read_pdf():
    if not get_current_user():
        return None, (jsonify(error="請先登入。"), 401)
    file = request.files.get("file")
    if not file or not file.filename:
        return None, (jsonify(error="沒有收到檔案，請重新選一次。"), 400)
    if not file.filename.lower().endswith(".pdf"):
        return None, (jsonify(error="只有 PDF 可以這樣調整。"), 400)
    data = file.read()
    try:
        input_guard.check_file_content(file.filename, data)   # 空檔、內容和副檔名不符（上傳防呆規定 2、3）
    except ValueError as exc:
        return None, (jsonify(error=str(exc)), 400)
    return data, None


@pdf_edit_bp.post("/upload/pdf-pages")
def pdf_pages():
    data, error = _read_pdf()
    if error:
        return error
    try:
        return jsonify(pages=pdf_edit.render_pages(data))
    except pdf_edit.PdfEditError as exc:
        return jsonify(error=str(exc)), 400


@pdf_edit_bp.post("/upload/pdf-apply")
def pdf_apply():
    data, error = _read_pdf()
    if error:
        return error
    try:
        edits = json.loads(request.form.get("edits") or "null")
    except ValueError:
        return jsonify(error="調整設定格式不對，請重新選檔。"), 400
    try:
        out = pdf_edit.apply(data, edits)
    except pdf_edit.PdfEditError as exc:
        return jsonify(error=str(exc)), 400
    return Response(out, mimetype="application/pdf", headers={"Cache-Control": "no-store"})
