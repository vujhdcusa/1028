"""管理員的「檔案存放設定」：看新上傳的檔案存在哪裡、連上或中斷 Google 雲端硬碟。

規則見 app/services/storage_service.py；設定步驟見 docs/03_開發紀錄/01_參考與環境設定/Google雲端硬碟存放_設定步驟.md。
"""

# 【這個檔案有哪些功能】報告時在 Antigravity 按 Ctrl+Shift+F 搜尋編號（例如 S-06）就能找到畫面、程式、資料表三層。
#   A-39 檔案存放設定（/admin/storage）
#   A-40 Google 雲端儲存授權回來（/admin/storage/google/callback）
#   A-41 舊檔搬進學生資料夾（/admin/storage/migration）
# 每個函式上方都有「┌ … 現場要改的話」說明：先看那段，再照著改。
from flask import Blueprint, abort, current_app, redirect, render_template, request, session, url_for

from app.extensions import db
from app.models import AuditLog
from app.routes.main import get_current_user, role_required
from app.services import storage_service

storage_bp = Blueprint("storage", __name__)

STATE = "google_storage_state"
MESSAGES = {
    "unconfigured": ("warn", "Google 尚未設定（.env 的 OAuth 欄位沒填齊），新上傳的檔案繼續存本機。"),
    "connected": ("ok", "已連上 Google 雲端硬碟（只授權本系統建立的檔案）。"),
    "denied": ("warn", "沒有完成 Google 授權，新上傳的檔案繼續存本機。"),
    "unavailable": ("warn", "Google 暫時無法使用，新上傳的檔案繼續存本機，稍後再試。"),
    "disconnected": ("ok", "已中斷 Google 雲端硬碟，新上傳的檔案改存本機；已經存在雲端的檔案要重新連線才讀得到（本機快取仍可用）。"),
    "bad_client": ("warn", storage_service.DriveCredentialError.user_message),
    "redirect_mismatch": ("warn", storage_service.DriveRedirectMismatch.user_message),
    "api_disabled": ("warn", storage_service.DriveApiDisabled.user_message),
}
_CALLBACK_STATUS = {storage_service.DriveCredentialError: "bad_client",
                    storage_service.DriveRedirectMismatch: "redirect_mismatch",
                    storage_service.DriveApiDisabled: "api_disabled"}
CONFIRM_TEXT = "確定搬移"


def _log(action, **detail):
    db.session.add(AuditLog(user_id=get_current_user().id, action=action, target_type="system_setting",
                            detail_json=detail))
    db.session.commit()


# ┌ 檔案存放設定
# │ 這是什麼：使用者打開就會看到的頁面
# │ 網址：GET /admin/storage
# │ 誰能用：系統管理員（看上面的 @role_required）
# │ 畫面檔：app/templates/admin_storage.html
# │ 主要規則在：app/services/storage_service.py 的 active_backend_name()、app/services/storage_service.py 的 check_settings()、app/services/storage_service.py 的 configured()、app/services/storage_service.py 的 last_check()、app/services/storage_service.py 的 token_holder()、app/services/storage_service.py 的 wants_drive()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/admin_storage.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 A-39 檔案存放設定｜程式
@storage_bp.get("/admin/storage")
@role_required("admin")
def settings_page():
    config = current_app.config
    # 顯示畫面：app/templates/admin_storage.html
    return render_template(
        "admin_storage.html",
        user=get_current_user(),
        active=storage_service.active_backend_name(),
        wants_drive=storage_service.wants_drive(config),
        configured=storage_service.configured(config),
        connected=storage_service.token_holder(current_app).connected,
        message=MESSAGES.get(request.args.get("status", "")),
        folder_name=storage_service.FOLDER_NAME,
        checks=storage_service.check_settings(config),
        last_check=storage_service.last_check(current_app),
        last_error=storage_service.token_holder(current_app).last_error,
    )


# ┌ 送出動作：按下「連接」類按鈕後的處理（屬於「Google 雲端儲存授權回來」頁面上的按鈕或表單；函式名 connect）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /admin/storage/google/connect
# │ 誰能用：系統管理員（看上面的 @role_required）
# │ 主要規則在：app/services/storage_service.py 的 authorization_url()、app/services/storage_service.py 的 configured()、app/services/storage_service.py 的 new_state()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 A-40 Google 雲端儲存授權回來｜程式（送出動作）
@storage_bp.post("/admin/storage/google/connect")
@role_required("admin")
def connect():
    if not storage_service.configured(current_app.config):
        # 處理完跳到「檔案存放設定」（A-39）
        return redirect(url_for("storage.settings_page", status="unconfigured"))
    session[STATE] = storage_service.new_state()
    return redirect(storage_service.authorization_url(current_app.config, session[STATE]))


# ┌ Google 雲端儲存授權回來
# │ 這是什麼：跟著主功能走的附屬網址（下載、授權回來、進度查詢或看原檔）
# │ 網址：GET /admin/storage/google/callback
# │ 誰能用：系統管理員（看上面的 @role_required）
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）
# │ 主要規則在：app/services/storage_service.py 的 client_for()、app/services/storage_service.py 的 token_holder()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 A-40 Google 雲端儲存授權回來｜程式
@storage_bp.get("/admin/storage/google/callback")
@role_required("admin")
def callback():
    expected = session.pop(STATE, None)
    if not expected or request.args.get("state") != expected:
        # 送來的資料格式不對，顯示錯誤（400）
        abort(400, description="Google 授權狀態不符，請回到檔案存放設定重新連線。")
    code = request.args.get("code")
    if request.args.get("error") or not code:
        # 處理完跳到「檔案存放設定」（A-39）
        return redirect(url_for("storage.settings_page", status="denied"))
    try:
        token = storage_service.client_for(current_app).exchange_code(code)
    except storage_service.DriveAuthExpired:
        # 處理完跳到「檔案存放設定」（A-39）
        return redirect(url_for("storage.settings_page", status="denied"))
    except storage_service.DriveError as error:
        # 處理完跳到「檔案存放設定」（A-39）
        return redirect(url_for("storage.settings_page", status=_CALLBACK_STATUS.get(type(error), "unavailable")))
    storage_service.token_holder(current_app).set(token)
    _log("system.storage_google_connected")
    # 處理完跳到「檔案存放設定」（A-39）
    return redirect(url_for("storage.settings_page", status="connected"))


# ┌ 送出動作：按下「中斷連線」類按鈕後的處理（屬於「Google 雲端儲存授權回來」頁面上的按鈕或表單；函式名 disconnect）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /admin/storage/google/disconnect
# │ 誰能用：系統管理員（看上面的 @role_required）
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）
# │ 主要規則在：app/services/storage_service.py 的 token_holder()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 A-40 Google 雲端儲存授權回來｜程式（送出動作）
@storage_bp.post("/admin/storage/google/disconnect")
@role_required("admin")
def disconnect():
    storage_service.token_holder(current_app).clear()
    _log("system.storage_google_disconnected")
    # 處理完跳到「檔案存放設定」（A-39）
    return redirect(url_for("storage.settings_page", status="disconnected"))


# ┌ 送出動作：測試連線：只讀帳號資訊、確認系統資料夾，不上傳也不刪檔。結果留在記憶體給設定頁顯示。（屬於「Google 雲端儲存授權回來」頁面上的按鈕或表單；函式名 test_connection）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /admin/storage/google/test
# │ 誰能用：系統管理員（看上面的 @role_required）
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）
# │ 主要規則在：app/services/storage_service.py 的 test_connection()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 A-40 Google 雲端儲存授權回來｜程式（送出動作）
@storage_bp.post("/admin/storage/google/test")
@role_required("admin")
def test_connection():
    """測試連線：只讀帳號資訊、確認系統資料夾，不上傳也不刪檔。結果留在記憶體給設定頁顯示。"""
    result = storage_service.test_connection(current_app._get_current_object())
    _log("system.storage_google_test", ok=result["ok"],
         failed_step=next((step["label"] for step in result["steps"] if not step["ok"]), None))
    return redirect(url_for("storage.settings_page") + "#connection-test")


# ┌ 舊檔搬進學生資料夾
# │ 這是什麼：使用者打開就會看到的頁面；舊檔搬進學生資料夾：GET 預覽、POST 試跑；兩者都不改任何資料。
# │ 網址：GET、POST /admin/storage/migration
# │ 誰能用：系統管理員（看上面的 @role_required）
# │ 畫面檔：app/templates/admin_storage_migration.html
# │ 讀寫的資料表：學習歷程產出（LearningProfileOutput）、學習歷程成果（Portfolio）、成果佐證（PortfolioEvidence）、原始文件（SourceDocument）、使用者帳號（User）
# │ 主要規則在：app/services/storage_migration.py 的 blockers()、app/services/storage_migration.py 的 dry_run()、app/services/storage_migration.py 的 preview()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/admin_storage_migration.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 A-41 舊檔搬進學生資料夾｜程式
@storage_bp.route("/admin/storage/migration", methods=["GET", "POST"])
@role_required("admin")
def migration_page():
    """舊檔搬進學生資料夾：GET 預覽、POST 試跑；兩者都不改任何資料。"""
    from app.services import storage_migration
    dry = request.method == "POST"
    result = storage_migration.dry_run() if dry else storage_migration.preview()
    if not dry:
        result["blockers"] = storage_migration.blockers()
    # 顯示畫面：app/templates/admin_storage_migration.html
    return render_template("admin_storage_migration.html", user=get_current_user(), result=result, dry=dry,
                           kinds=storage_migration.KIND_LABELS, statuses=storage_migration.STATUS_LABELS,
                           confirm_text=CONFIRM_TEXT, outcome=None, error=None)


# ┌ 送出動作：真的搬：要輸入確認文字；本機原檔保留，只在旁邊寫 .migrated.json。（屬於「舊檔搬進學生資料夾」頁面上的按鈕或表單；函式名 migration_execute）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /admin/storage/migration/execute
# │ 誰能用：系統管理員（看上面的 @role_required）
# │ 畫面檔：app/templates/admin_storage_migration.html
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、學習歷程產出（LearningProfileOutput）、學習歷程成果（Portfolio）、成果佐證（PortfolioEvidence）、原始文件（SourceDocument）、使用者帳號（User）
# │ 主要規則在：app/services/storage_migration.py 的 blockers()、app/services/storage_migration.py 的 execute()、app/services/storage_migration.py 的 preview()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/admin_storage_migration.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 A-41 舊檔搬進學生資料夾｜程式（送出動作）
@storage_bp.post("/admin/storage/migration/execute")
@role_required("admin")
def migration_execute():
    """真的搬：要輸入確認文字；本機原檔保留，只在旁邊寫 .migrated.json。"""
    from app.services import storage_migration
    error = outcome = None
    if request.form.get("confirm", "").strip() != CONFIRM_TEXT:
        error = f"請在確認欄輸入「{CONFIRM_TEXT}」才會執行。"
    else:
        try:
            outcome = storage_migration.execute(get_current_user())
        except RuntimeError as exc:
            error = f"還不能搬：{exc}"
    result = storage_migration.preview()
    result["blockers"] = storage_migration.blockers()
    return render_template("admin_storage_migration.html", user=get_current_user(), result=result, dry=False,
                           kinds=storage_migration.KIND_LABELS, statuses=storage_migration.STATUS_LABELS,
                           confirm_text=CONFIRM_TEXT, outcome=outcome, error=error), (400 if error else 200)
