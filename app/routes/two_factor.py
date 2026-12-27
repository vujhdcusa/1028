"""雙重驗證的頁面（2026-11-09）。

登入流程：帳號密碼或學校 Google 驗證成功 → main._finish_login 交給 start()，這時還沒寫入 session["user_id"]
→ 已開啟的人到「輸入驗證碼」，還沒開啟且規定要開的人到「設定」→ 成功後才由 main._complete_login 真正登入。
所以既有頁面的權限檢查都不用改。
"""

# 【這個檔案有哪些功能】報告時在 Antigravity 按 Ctrl+Shift+F 搜尋編號（例如 S-06）就能找到畫面、程式、資料表三層。
#   C-37 登入第二步驗證（/login/two-factor）
#   C-38 設定第二步驗證（/login/two-factor/setup）
#   C-39 雙重驗證（/account/two-factor）
# 每個函式上方都有「┌ … 現場要改的話」說明：先看那段，再照著改。
from flask import Blueprint, abort, current_app, jsonify, redirect, render_template, request, session, url_for

from app.extensions import db
from app.models import User
from app.routes.main import get_current_user, role_required
from app.services import passkey, two_factor

two_factor_bp = Blueprint("two_factor", __name__)

PENDING = "two_factor_user"
NEXT = "two_factor_next"
SETUP_SECRET = "two_factor_setup_secret"
ACCOUNT_SECRET = "two_factor_account_secret"


@two_factor_bp.before_request
def closed_when_hidden():
    """管理員在「功能開關」隱藏雙重驗證時（2026-11-25）：登入中的第二步回到登入頁重新登入（登入流程已不要求驗證碼），
    帳號頁的雙重驗證顯示「此功能目前未開放」。金鑰、備用碼都不動。"""
    from app.services import feature_switches
    if feature_switches.is_enabled("two_factor"):
        return None
    # 11-28：管理員的第二步驗證不受開關影響（登入中的管理員、已登入的管理員管理自己的驗證方式）
    pending = _pending_user()
    current = get_current_user()
    if (pending and pending.role == "admin") or (current and current.role == "admin"):
        return None
    if request.endpoint in ("two_factor.verify_page", "two_factor.setup_page",
                            "two_factor.login_passkey", "two_factor.login_passkey_options"):
        for key in (PENDING, NEXT, SETUP_SECRET):
            session.pop(key, None)
        return redirect(url_for("main.login"))
    if current is None:  # 12-28 攻擊測試 X-07：沒登入的人先擋（401），不先顯示「未開放」
        abort(401)
    return feature_switches.closed_response("two_factor")


def start(user, next_path):
    """密碼或 Google 驗證成功後呼叫：記下「等待第二步」的帳號，轉到驗證或設定頁。"""
    session.clear()
    session[PENDING] = user.id
    session[NEXT] = next_path
    endpoint = "two_factor.verify_page" if user.two_factor_enabled else "two_factor.setup_page"
    return redirect(url_for(endpoint))


def needs_second_step(user):
    if two_factor.demo_site():
        return False
    return user.two_factor_enabled or two_factor.required_for(user)


def _pending_user():
    user_id = session.get(PENDING)
    user = db.session.get(User, user_id) if user_id else None
    return user if user and user.is_active else None


def _complete(user):
    from app.routes.main import _complete_login
    return _complete_login(user, session.get(NEXT))


def _locked_message(user):
    """錯誤次數記在資料庫（操作紀錄），清掉 Cookie 重新登入也算同一個帳號。"""
    from app.services import login_guard
    is_locked, minutes = login_guard.two_factor_status(user)
    return login_guard.two_factor_locked_message(minutes) if is_locked else None


# ┌ 登入第二步驗證
# │ 這是什麼：使用者打開就會看到的頁面
# │ 網址：GET、POST /login/two-factor
# │ 畫面檔：app/templates/two_factor_verify.html
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、使用者帳號（User）、備用驗證碼（UserBackupCode）、通行金鑰（UserPasskey）
# │ 主要規則在：app/services/login_guard.py 的 record_two_factor_failure()、app/services/login_guard.py 的 two_factor_locked_message()、app/services/login_guard.py 的 two_factor_status()、app/services/passkey.py 的 count()、app/services/two_factor.py 的 verify()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/two_factor_verify.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 C-37 登入第二步驗證｜程式
@two_factor_bp.route("/login/two-factor", methods=["GET", "POST"])
def verify_page():
    user = _pending_user()
    if user is None or not user.two_factor_enabled:
        # 處理完跳到「登入」（C-21）
        return redirect(url_for("main.login"))
    page = lambda **extra: render_template("two_factor_verify.html", user=user,  # noqa: E731
                                           has_passkey=passkey.count(user) > 0, **extra)
    locked = _locked_message(user)
    if locked:
        return page(error=locked), 429
    if request.method == "GET":
        return page()
    if two_factor.verify(user, request.form.get("code", "")) is None:
        from app.services import login_guard
        left = login_guard.record_two_factor_failure(user)
        if left <= 0:
            return page(error=_locked_message(user)), 429
        return page(error=f"驗證碼不正確，請看手機上最新的六位數再試一次（還可以試 {left} 次）。"), 400
    # 到這一行才真的存進資料庫（前面都只是準備）
    db.session.commit()
    return _complete(user)


# ┌ 送出動作：登入第二步改用通行金鑰：先拿挑戰值（2026-11-28）。（屬於「設定第二步驗證」頁面上的按鈕或表單；函式名 login_passkey_options）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /login/two-factor/passkey/options
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、使用者帳號（User）、通行金鑰（UserPasskey）
# │ 主要規則在：app/services/login_guard.py 的 two_factor_locked_message()、app/services/login_guard.py 的 two_factor_status()、app/services/passkey.py 的 authentication_options()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 C-38 設定第二步驗證｜程式（送出動作）
@two_factor_bp.post("/login/two-factor/passkey/options")
def login_passkey_options():
    """登入第二步改用通行金鑰：先拿挑戰值（2026-11-28）。"""
    user = _pending_user()
    if user is None or not user.two_factor_enabled:
        return jsonify(error="登入已逾時，請回登入頁重新登入。"), 401
    if _locked_message(user):
        return jsonify(error=_locked_message(user)), 429
    try:
        return _options_response(passkey.authentication_options(user))
    except passkey.PasskeyError as exc:
        return jsonify(error=str(exc)), 400


# ┌ 送出動作：按下「登入」類按鈕後的處理（屬於「設定第二步驗證」頁面上的按鈕或表單；函式名 login_passkey）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /login/two-factor/passkey
# │ 畫面檔：app/templates/two_factor_verify.html
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、使用者帳號（User）、通行金鑰（UserPasskey）
# │ 主要規則在：app/services/login_guard.py 的 record_two_factor_failure()、app/services/login_guard.py 的 two_factor_locked_message()、app/services/login_guard.py 的 two_factor_status()、app/services/passkey.py 的 finish_authentication()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/two_factor_verify.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 C-38 設定第二步驗證｜程式（送出動作）
@two_factor_bp.post("/login/two-factor/passkey")
def login_passkey():
    user = _pending_user()
    if user is None or not user.two_factor_enabled:
        # 處理完跳到「登入」（C-21）
        return redirect(url_for("main.login"))
    page = lambda **extra: render_template("two_factor_verify.html", user=user, has_passkey=True, **extra)  # noqa: E731
    locked = _locked_message(user)
    if locked:
        return page(error=locked), 429
    try:
        passkey.finish_authentication(user, request.form.get("credential", ""))
    except passkey.PasskeyError as exc:
        from app.services import login_guard
        left = login_guard.record_two_factor_failure(user)
        if left <= 0:
            return page(error=_locked_message(user)), 429
        return page(error=f"{exc}（還可以試 {left} 次）"), 400
    # 到這一行才真的存進資料庫（前面都只是準備）
    db.session.commit()
    return _complete(user)


def _options_response(options_json):
    """把套件產生的 JSON 字串原樣回給瀏覽器。"""
    return current_app.response_class(options_json, mimetype="application/json")


def _setup_context(user, secret):
    uri = two_factor.provisioning_uri(user, secret)
    return {"qr_svg": two_factor.qr_svg(uri), "secret_text": two_factor.format_secret(secret)}


# ┌ 設定第二步驗證
# │ 這是什麼：使用者打開就會看到的頁面
# │ 網址：GET、POST /login/two-factor/setup
# │ 畫面檔：app/templates/two_factor_backup_codes.html、app/templates/two_factor_setup.html、app/templates/two_factor_local_only.html
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、使用者帳號（User）、備用驗證碼（UserBackupCode）
# │ 主要規則在：app/services/two_factor.py 的 direct_local_request()、app/services/two_factor.py 的 enable()、app/services/two_factor.py 的 first_setup_must_be_local()、app/services/two_factor.py 的 format_secret()、app/services/two_factor.py 的 new_secret()、app/services/two_factor.py 的 provisioning_uri()……
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/two_factor_backup_codes.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 C-38 設定第二步驗證｜程式
@two_factor_bp.route("/login/two-factor/setup", methods=["GET", "POST"])
def setup_page():
    user = _pending_user()
    if user is None:
        # 處理完跳到「登入」（C-21）
        return redirect(url_for("main.login"))
    if user.two_factor_enabled:
        # 處理完跳到「登入第二步驗證」（C-37）
        return redirect(url_for("two_factor.verify_page"))
    if two_factor.first_setup_must_be_local(user) and not two_factor.direct_local_request():
        # 風險評鑑 R4：示範站密碼公開，第一次綁定只能在伺服器電腦上做，避免被別人搶先綁上手機
        for key in (PENDING, NEXT, SETUP_SECRET):
            session.pop(key, None)
        return render_template("two_factor_local_only.html"), 403
    secret = session.get(SETUP_SECRET) or two_factor.new_secret()
    session[SETUP_SECRET] = secret
    context = _setup_context(user, secret)
    if request.method == "GET":
        # 顯示畫面：app/templates/two_factor_setup.html
        return render_template("two_factor_setup.html", user=user, during_login=True, **context)
    codes = two_factor.enable(user, secret, request.form.get("code", ""))
    if codes is None:
        return render_template("two_factor_setup.html", user=user, during_login=True,
                               error="驗證碼不正確。請確認已掃描這個 QR code，再輸入手機上最新的六位數。", **context), 400
    # 到這一行才真的存進資料庫（前面都只是準備）
    db.session.commit()
    response = _complete(user)  # 真正登入（清掉等待中的狀態）
    # 顯示畫面：app/templates/two_factor_backup_codes.html
    return render_template("two_factor_backup_codes.html", user=user, codes=codes,
                           continue_url=response.location)


# ---- 登入後自己管理（帳號選單「雙重驗證」）----

# ┌ 雙重驗證
# │ 這是什麼：使用者打開就會看到的頁面
# │ 網址：GET /account/two-factor
# │ 誰能用：學生、導師、科辦教職員、系統管理員（看上面的 @role_required）
# │ 畫面檔：app/templates/two_factor_account.html
# │ 讀寫的資料表：備用驗證碼（UserBackupCode）、通行金鑰（UserPasskey）
# │ 主要規則在：app/services/passkey.py 的 passkeys_for()、app/services/two_factor.py 的 format_secret()、app/services/two_factor.py 的 new_secret()、app/services/two_factor.py 的 provisioning_uri()、app/services/two_factor.py 的 qr_svg()、app/services/two_factor.py 的 remaining_backup_codes()……
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/two_factor_account.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 C-39 雙重驗證｜程式
@two_factor_bp.get("/account/two-factor")
@role_required("student", "teacher", "staff", "admin")
def account_page():
    user = get_current_user()
    context = {}
    if not user.two_factor_enabled:
        secret = session.get(ACCOUNT_SECRET) or two_factor.new_secret()
        session[ACCOUNT_SECRET] = secret
        context = _setup_context(user, secret)
    # 顯示畫面：app/templates/two_factor_account.html
    return render_template("two_factor_account.html", user=user, required=two_factor.required_for(user),
                           remaining=two_factor.remaining_backup_codes(user) if user.two_factor_enabled else 0,
                           passkeys=passkey.passkeys_for(user) if user.two_factor_enabled else [],
                           error=request.args.get("error"), notice=request.args.get("notice"), **context)


# ┌ 送出動作：處理頁面送出的資料（屬於「雙重驗證」頁面上的按鈕或表單；函式名 account_enable）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /account/two-factor/enable
# │ 誰能用：學生、導師、科辦教職員、系統管理員（看上面的 @role_required）
# │ 畫面檔：app/templates/two_factor_backup_codes.html
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、備用驗證碼（UserBackupCode）
# │ 主要規則在：app/services/two_factor.py 的 enable()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/two_factor_backup_codes.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 C-39 雙重驗證｜程式（送出動作）
@two_factor_bp.post("/account/two-factor/enable")
@role_required("student", "teacher", "staff", "admin")
def account_enable():
    user = get_current_user()
    secret = session.get(ACCOUNT_SECRET)
    if user.two_factor_enabled or not secret:
        # 處理完跳到「雙重驗證」（C-39）
        return redirect(url_for("two_factor.account_page"))
    codes = two_factor.enable(user, secret, request.form.get("code", ""))
    if codes is None:
        # 處理完跳到「雙重驗證」（C-39）
        return redirect(url_for("two_factor.account_page", error="驗證碼不正確，請掃描後輸入手機上最新的六位數。"))
    session.pop(ACCOUNT_SECRET, None)
    # 到這一行才真的存進資料庫（前面都只是準備）
    db.session.commit()
    # 顯示畫面：app/templates/two_factor_backup_codes.html
    return render_template("two_factor_backup_codes.html", user=user, codes=codes,
                           continue_url=url_for("two_factor.account_page"))


# ┌ 送出動作：處理頁面送出的資料（屬於「雙重驗證」頁面上的按鈕或表單；函式名 account_backup_codes）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /account/two-factor/backup-codes
# │ 誰能用：學生、導師、科辦教職員、系統管理員（看上面的 @role_required）
# │ 畫面檔：app/templates/two_factor_backup_codes.html
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、備用驗證碼（UserBackupCode）
# │ 主要規則在：app/services/two_factor.py 的 regenerate_backup_codes()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/two_factor_backup_codes.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 C-39 雙重驗證｜程式（送出動作）
@two_factor_bp.post("/account/two-factor/backup-codes")
@role_required("student", "teacher", "staff", "admin")
def account_backup_codes():
    user = get_current_user()
    if not user.two_factor_enabled:
        # 送來的資料格式不對，顯示錯誤（400）
        abort(400)
    codes = two_factor.regenerate_backup_codes(user)
    # 到這一行才真的存進資料庫（前面都只是準備）
    db.session.commit()
    # 顯示畫面：app/templates/two_factor_backup_codes.html
    return render_template("two_factor_backup_codes.html", user=user, codes=codes,
                           continue_url=url_for("two_factor.account_page"))


# ┌ 送出動作：處理頁面送出的資料（屬於「雙重驗證」頁面上的按鈕或表單；函式名 account_disable）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /account/two-factor/disable
# │ 誰能用：學生、導師、科辦教職員、系統管理員（看上面的 @role_required）
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、備用驗證碼（UserBackupCode）、通行金鑰（UserPasskey）
# │ 主要規則在：app/services/two_factor.py 的 required_for()、app/services/two_factor.py 的 reset()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 C-39 雙重驗證｜程式（送出動作）
@two_factor_bp.post("/account/two-factor/disable")
@role_required("student", "teacher", "staff", "admin")
def account_disable():
    user = get_current_user()
    if two_factor.required_for(user):
        # 沒有權限就擋下來，顯示「沒有權限」（403）
        abort(403)  # 規定要開時不能自己關
    two_factor.reset(user, user, reason="self")
    # 到這一行才真的存進資料庫（前面都只是準備）
    db.session.commit()
    # 處理完跳到「雙重驗證」（C-39）
    return redirect(url_for("two_factor.account_page"))


# ---- 通行金鑰（2026-11-28，app/services/passkey.py）----

# ┌ 送出動作：處理頁面送出的資料（屬於「雙重驗證」頁面上的按鈕或表單；函式名 passkey_register_options）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /account/two-factor/passkeys/options
# │ 誰能用：學生、導師、科辦教職員、系統管理員（看上面的 @role_required）
# │ 讀寫的資料表：通行金鑰（UserPasskey）
# │ 主要規則在：app/services/passkey.py 的 registration_options()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 C-39 雙重驗證｜程式（送出動作）
@two_factor_bp.post("/account/two-factor/passkeys/options")
@role_required("student", "teacher", "staff", "admin")
def passkey_register_options():
    try:
        return _options_response(passkey.registration_options(get_current_user()))
    except passkey.PasskeyError as exc:
        return jsonify(error=str(exc)), 400


# ┌ 送出動作：處理頁面送出的資料（屬於「雙重驗證」頁面上的按鈕或表單；函式名 passkey_register）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /account/two-factor/passkeys
# │ 誰能用：學生、導師、科辦教職員、系統管理員（看上面的 @role_required）
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、通行金鑰（UserPasskey）
# │ 主要規則在：app/services/passkey.py 的 finish_registration()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 C-39 雙重驗證｜程式（送出動作）
@two_factor_bp.post("/account/two-factor/passkeys")
@role_required("student", "teacher", "staff", "admin")
def passkey_register():
    user = get_current_user()
    try:
        passkey.finish_registration(user, request.form.get("credential", ""), request.form.get("name"))
    except passkey.PasskeyError as exc:
        db.session.rollback()
        return redirect(url_for("two_factor.account_page", error=str(exc)) + "#passkeys")
    # 到這一行才真的存進資料庫（前面都只是準備）
    db.session.commit()
    return redirect(url_for("two_factor.account_page", notice="已新增通行金鑰。下次登入可以直接用它。") + "#passkeys")


# ┌ 送出動作：按下「改名」類按鈕後的處理（屬於「雙重驗證」頁面上的按鈕或表單；函式名 passkey_rename）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /account/two-factor/passkeys/<int:passkey_id>/rename
# │ 誰能用：學生、導師、科辦教職員、系統管理員（看上面的 @role_required）
# │ 讀寫的資料表：通行金鑰（UserPasskey）
# │ 主要規則在：app/services/passkey.py 的 rename()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 C-39 雙重驗證｜程式（送出動作）
@two_factor_bp.post("/account/two-factor/passkeys/<int:passkey_id>/rename")
@role_required("student", "teacher", "staff", "admin")
def passkey_rename(passkey_id):
    if not passkey.rename(get_current_user(), passkey_id, request.form.get("name")):
        # 找不到這筆資料，顯示「找不到」（404）
        abort(404)
    # 到這一行才真的存進資料庫（前面都只是準備）
    db.session.commit()
    return redirect(url_for("two_factor.account_page") + "#passkeys")


# ┌ 送出動作：按下「移除」類按鈕後的處理（屬於「雙重驗證」頁面上的按鈕或表單；函式名 passkey_remove）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /account/two-factor/passkeys/<int:passkey_id>/remove
# │ 誰能用：學生、導師、科辦教職員、系統管理員（看上面的 @role_required）
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、通行金鑰（UserPasskey）
# │ 主要規則在：app/services/passkey.py 的 remove()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 C-39 雙重驗證｜程式（送出動作）
@two_factor_bp.post("/account/two-factor/passkeys/<int:passkey_id>/remove")
@role_required("student", "teacher", "staff", "admin")
def passkey_remove(passkey_id):
    user = get_current_user()
    if not passkey.remove(user, passkey_id, user):
        # 找不到這筆資料，顯示「找不到」（404）
        abort(404)
    # 到這一行才真的存進資料庫（前面都只是準備）
    db.session.commit()
    return redirect(url_for("two_factor.account_page", notice="已移除通行金鑰。") + "#passkeys")
