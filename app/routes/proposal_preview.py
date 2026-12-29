"""公開的新構想展示頁與本機 Google Drive 選檔驗證流程。"""

# 【這個檔案有哪些功能】報告時在 Antigravity 按 Ctrl+Shift+F 搜尋編號（例如 S-06）就能找到畫面、程式、資料表三層。
#   C-35 企劃預覽（/proposal-preview）
# 每個函式上方都有「┌ … 現場要改的話」說明：先看那段，再照著改。
from flask import Blueprint, current_app, jsonify, render_template, request

from app.services.google_drive_preview import (
    GoogleDriveAuthorizationError,
    GoogleDriveUnavailableError,
    get_selected_file_metadata,
)


proposal_preview_bp = Blueprint("proposal_preview", __name__)


def _drive_preview_settings():
    values = {
        "client_id": str(current_app.config.get("GOOGLE_OAUTH_CLIENT_ID") or "").strip(),
        "picker_api_key": str(current_app.config.get("GOOGLE_PICKER_API_KEY") or "").strip(),
        "project_number": str(current_app.config.get("GOOGLE_CLOUD_PROJECT_NUMBER") or "").strip(),
    }
    enabled = (
        current_app.config.get("FLASK_ENV") != "production"
        and current_app.config.get("GOOGLE_DRIVE_PREVIEW_ENABLED", False)
        and all(values.values())
    )
    return values, bool(enabled)


# ┌ 企劃預覽
# │ 這是什麼：使用者打開就會看到的頁面
# │ 網址：GET /proposal-preview
# │ 畫面檔：app/templates/proposal_preview.html
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/proposal_preview.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 C-35 企劃預覽｜程式
@proposal_preview_bp.get("/proposal-preview")
def proposal_preview():
    settings, drive_enabled = _drive_preview_settings()
    # 顯示畫面：app/templates/proposal_preview.html
    return render_template(
        "proposal_preview.html",
        drive_enabled=drive_enabled,
        google_client_id=settings["client_id"] if drive_enabled else "",
        google_picker_api_key=settings["picker_api_key"] if drive_enabled else "",
        google_project_number=settings["project_number"] if drive_enabled else "",
    )


# ┌ 送出動作：處理頁面送出的資料（屬於「企劃預覽」頁面上的按鈕或表單；函式名 proposal_preview_drive_file）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /proposal-preview/drive-file
# │ 主要規則在：app/services/google_drive_preview.py 的 get_selected_file_metadata()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 C-35 企劃預覽｜程式（送出動作）
@proposal_preview_bp.post("/proposal-preview/drive-file")
def proposal_preview_drive_file():
    _settings, drive_enabled = _drive_preview_settings()
    if not drive_enabled:
        return jsonify(error="Google Drive 展示尚未設定，請先完成本機 OAuth 設定。"), 503

    file_id = request.form.get("file_id", "")
    access_token = request.form.get("access_token", "")
    try:
        selected_file = get_selected_file_metadata(file_id, access_token)
    except ValueError as error:
        return jsonify(error="Google Drive 沒有回傳可使用的檔案。"), 400
    except GoogleDriveAuthorizationError:
        return jsonify(error="Google 權限已失效或未授權此檔案，請重新選取。"), 403
    except GoogleDriveUnavailableError:
        return jsonify(error="目前無法連線 Google Drive，請稍後再試。"), 502

    # 回傳資料給網頁上的 JavaScript（不是整頁畫面）
    return jsonify(file=selected_file)
