"""上傳前調整 PDF 的兩個網址（2026-12-02）。只在記憶體裡處理，不存檔、不寫資料庫；要登入才能用。"""

# 【這個檔案有哪些功能】報告時在 Antigravity 按 Ctrl+Shift+F 搜尋編號（例如 S-06）就能找到畫面、程式、資料表三層。
#   C-19 公開首頁（/）
# 每個函式上方都有「┌ … 現場要改的話」說明：先看那段，再照著改。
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
        return None, (jsonify(error="沒有收到檔案，請重新選一次。", fatal=True), 400)
    if not file.filename.lower().endswith(".pdf"):
        return None, (jsonify(error="只有 PDF 可以這樣調整。", fatal=True), 400)
    data = file.read()
    try:
        input_guard.check_file_content(file.filename, data)   # 空檔、內容和副檔名不符（上傳防呆規定 2、3）
    except ValueError as exc:
        # 12-28 測試報告 F034：空檔、內容不是 PDF 的，正式上傳也會被擋 → fatal 讓畫面直接擋下，不提供「用原圖」
        return None, (jsonify(error=str(exc), fatal=True), 400)
    return data, None


# ┌ 送出動作：處理頁面送出的資料（屬於「公開首頁」頁面上的按鈕或表單；函式名 pdf_pages）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /upload/pdf-pages
# │ 主要規則在：app/services/input_guard.py 的 check_file_content()、app/services/pdf_edit.py 的 render_pages()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 C-19 公開首頁｜程式（送出動作）
@pdf_edit_bp.post("/upload/pdf-pages")
def pdf_pages():
    data, error = _read_pdf()
    if error:
        return error
    try:
        # 回傳資料給網頁上的 JavaScript（不是整頁畫面）
        return jsonify(pages=pdf_edit.render_pages(data))
    except pdf_edit.PdfEditError as exc:
        return jsonify(error=str(exc)), 400


# ┌ 送出動作：按下「套用」類按鈕後的處理（屬於「公開首頁」頁面上的按鈕或表單；函式名 pdf_apply）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /upload/pdf-apply
# │ 主要規則在：app/services/input_guard.py 的 check_file_content()、app/services/pdf_edit.py 的 apply()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 C-19 公開首頁｜程式（送出動作）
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
