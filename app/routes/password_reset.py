"""登入頁「忘記密碼？」：用信箱驗證碼自己重設（使用者 2026-12-02 定案）。規則見 app/services/password_reset.py。"""

# 【這個檔案有哪些功能】報告時在 Antigravity 按 Ctrl+Shift+F 搜尋編號（例如 S-06）就能找到畫面、程式、資料表三層。
#   C-31 （待補說明）（/forgot-password）
#   C-32 （待補說明）（/forgot-password/code）
#   C-33 （待補說明）（/forgot-password/backup）
#   C-34 （待補說明）（/forgot-password/new）
# 每個函式上方都有「┌ … 現場要改的話」說明：先看那段，再照著改。
from flask import Blueprint, redirect, render_template, request, url_for

from app.services import password_policy
from app.services import password_reset as reset

password_reset_bp = Blueprint("password_reset", __name__)


@password_reset_bp.before_request
def _closed_by_switch():
    """12-02 使用者：忘記密碼收進管理員的功能開關（預設關）。關著時整組網址都顯示「此功能目前未開放」，不寄任何信。"""
    from app.services import feature_switches
    if not feature_switches.is_enabled("forgot_password"):
        return feature_switches.closed_response("forgot_password")
    return None

ERRORS = {
    reset.TOO_SOON: "剛剛才寄過，請等 {wait} 秒再重寄。",
    reset.HOURLY: "這個帳號 1 小時內已經寄了 5 次，請稍後再試，或找導師、系統管理員重設。",
    reset.WRONG: "驗證碼不正確或已過期。",
    reset.LOCKED: "驗證碼輸錯 5 次，這組已經作廢，請按「重新寄一組」。",
}

# 現場要改這兩句話的用字，直接改引號裡的中文
NO_ACCOUNT = "系統裡沒有這個帳號的資料，請確認有沒有打錯（學生填學號；老師、科辦填教職員帳號）。帳號還沒建立的話，請找導師或系統管理員。"
NO_BACKUP = "這個帳號沒有驗證過的備用信箱，沒辦法改寄。請找導師或系統管理員幫你重設密碼。"


def _page(step, status=200, **context):
    return render_template("forgot_password.html", step=step, data=reset.state() or {},
                           minutes=reset.CODE_MINUTES, rules=password_policy.rules_text(), **context), status


def _error(result, wait=0):
    return ERRORS.get(result, "").format(wait=wait)


# ┌ （待補說明）
# │ 這是什麼：使用者打開就會看到的頁面
# │ 網址：GET /forgot-password
# │ 畫面檔：app/templates/forgot_password.html
# │ 主要規則在：app/services/password_policy.py 的 rules_text()、app/services/password_reset.py 的 state()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/forgot_password.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 C-31 （待補說明）｜程式
@password_reset_bp.get("/forgot-password")
def start():
    return _page("account")


# ┌ 送出動作：按下「送出」類按鈕後的處理（屬於「（待補說明）」頁面上的按鈕或表單；函式名 start_submit）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /forgot-password
# │ 畫面檔：app/templates/forgot_password.html
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、忘記密碼驗證碼（PasswordResetCode）、使用者帳號（User）
# │ 主要規則在：app/services/password_policy.py 的 rules_text()、app/services/password_reset.py 的 clear()、app/services/password_reset.py 的 request_code()、app/services/password_reset.py 的 state()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/forgot_password.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 C-31 （待補說明）｜程式（送出動作）
@password_reset_bp.post("/forgot-password")
def start_submit():
    username = request.form.get("username", "").strip()
    if not username:
        return _page("account", 400, error="請輸入帳號。")
    from app.routes.main import ACCOUNT_PATTERN, BAD_ACCOUNT   # 12-02：和登入頁同一條帳號規則
    if not ACCOUNT_PATTERN.fullmatch(username):
        return _page("account", 400, error=BAD_ACCOUNT)
    reset.clear()
    # 12-03 使用者：打了系統裡沒有的帳號還能一路走到「改寄備用信箱」，應該直接說查不到。
    # （12-02 原本為了不讓外人試出哪些帳號存在，畫面一律說「如果帳號正確…」；使用者決定改成明講）
    if reset.find_user(username) is None:
        reset.note_unknown_account()
        return _page("account", 404, error=NO_ACCOUNT)
    result, wait = reset.request_code(username, "school")
    if result != reset.OK:
        return _page("account", 429, error=_error(result, wait))
    # 處理完跳到「（待補說明）」（C-32）
    return redirect(url_for("password_reset.code_page"))


# ┌ （待補說明）
# │ 這是什麼：使用者打開就會看到的頁面
# │ 網址：GET /forgot-password/code
# │ 畫面檔：app/templates/forgot_password.html
# │ 主要規則在：app/services/password_policy.py 的 rules_text()、app/services/password_reset.py 的 state()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/forgot_password.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 C-32 （待補說明）｜程式
@password_reset_bp.get("/forgot-password/code")
def code_page():
    if not reset.state():
        # 處理完跳到「（待補說明）」（C-31）
        return redirect(url_for("password_reset.start"))
    return _page("code", sent=request.args.get("sent"))


# ┌ 送出動作：按下「送出」類按鈕後的處理（屬於「（待補說明）」頁面上的按鈕或表單；函式名 code_submit）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /forgot-password/code
# │ 畫面檔：app/templates/forgot_password.html
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、忘記密碼驗證碼（PasswordResetCode）、使用者帳號（User）
# │ 主要規則在：app/services/password_policy.py 的 rules_text()、app/services/password_reset.py 的 state()、app/services/password_reset.py 的 verify_code()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/forgot_password.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 C-32 （待補說明）｜程式（送出動作）
@password_reset_bp.post("/forgot-password/code")
def code_submit():
    result = reset.verify_code(request.form.get("code", ""))
    if result == reset.START_OVER:
        # 處理完跳到「（待補說明）」（C-31）
        return redirect(url_for("password_reset.start"))
    if result == reset.OK:
        # 處理完跳到「（待補說明）」（C-34）
        return redirect(url_for("password_reset.new_password"))
    return _page("code", 400 if result == reset.WRONG else 429, error=_error(result))


# ┌ 送出動作：處理頁面送出的資料（屬於「（待補說明）」頁面上的按鈕或表單；函式名 resend）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /forgot-password/resend
# │ 畫面檔：app/templates/forgot_password.html
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、忘記密碼驗證碼（PasswordResetCode）、使用者帳號（User）
# │ 主要規則在：app/services/password_policy.py 的 rules_text()、app/services/password_reset.py 的 request_code()、app/services/password_reset.py 的 state()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/forgot_password.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 C-32 （待補說明）｜程式（送出動作）
@password_reset_bp.post("/forgot-password/resend")
def resend():
    data = reset.state()
    if not data:
        # 處理完跳到「（待補說明）」（C-31）
        return redirect(url_for("password_reset.start"))
    result, wait = reset.request_code(data.get("u"), data.get("ch") or "school")
    if result != reset.OK:
        return _page("code", 429, error=_error(result, wait))
    # 處理完跳到「（待補說明）」（C-32）
    return redirect(url_for("password_reset.code_page", sent="again"))


# ┌ （待補說明）
# │ 這是什麼：使用者打開就會看到的頁面
# │ 網址：GET /forgot-password/backup
# │ 畫面檔：app/templates/forgot_password.html
# │ 主要規則在：app/services/password_policy.py 的 rules_text()、app/services/password_reset.py 的 state()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/forgot_password.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 C-33 （待補說明）｜程式
@password_reset_bp.get("/forgot-password/backup")
def backup_page():
    if not reset.state():
        # 處理完跳到「（待補說明）」（C-31）
        return redirect(url_for("password_reset.start"))
    return _page("backup")


# ┌ 送出動作：按下「送出」類按鈕後的處理（屬於「（待補說明）」頁面上的按鈕或表單；函式名 backup_submit）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /forgot-password/backup
# │ 畫面檔：app/templates/forgot_password.html
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、忘記密碼驗證碼（PasswordResetCode）、使用者帳號（User）
# │ 主要規則在：app/services/password_policy.py 的 rules_text()、app/services/password_reset.py 的 request_code()、app/services/password_reset.py 的 state()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/forgot_password.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 C-33 （待補說明）｜程式（送出動作）
@password_reset_bp.post("/forgot-password/backup")
def backup_submit():
    data = reset.state()
    if not data:
        # 處理完跳到「（待補說明）」（C-31）
        return redirect(url_for("password_reset.start"))
    # 12-03 使用者：沒有驗證過備用信箱的帳號按了也像寄出去一樣，改成直接說明
    user = reset.find_user(data.get("u"))
    if user is not None and user.role != "admin" and not reset.backup_address(user):
        return _page("backup", 400, error=NO_BACKUP)
    result, wait = reset.request_code(data.get("u"), "backup")
    if result != reset.OK:
        return _page("backup", 429, error=_error(result, wait))
    # 處理完跳到「（待補說明）」（C-32）
    return redirect(url_for("password_reset.code_page", sent="backup"))


# ┌ （待補說明）
# │ 這是什麼：使用者打開就會看到的頁面
# │ 網址：GET、POST /forgot-password/new
# │ 畫面檔：app/templates/forgot_password.html
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、忘記密碼驗證碼（PasswordResetCode）、使用者帳號（User）
# │ 主要規則在：app/services/password_policy.py 的 rules_text()、app/services/password_reset.py 的 set_new_password()、app/services/password_reset.py 的 state()、app/services/password_reset.py 的 verified_user()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/forgot_password.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 C-34 （待補說明）｜程式
@password_reset_bp.route("/forgot-password/new", methods=["GET", "POST"])
def new_password():
    user = reset.verified_user()
    if user is None:
        return _page("expired", 400)
    if request.method == "GET":
        return _page("new")
    problems = reset.set_new_password(user, request.form.get("new_password", ""),
                                      request.form.get("confirm_password", ""))
    if problems:
        return _page("new", 400, problems=problems)
    return _page("done")
