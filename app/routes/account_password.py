"""帳號選單「修改密碼」（11-05 評審意見 1b，2026-11-10）。

輸入目前密碼與兩次新密碼 → 依 app/services/password_policy.py 檢查 → 存新密碼。
密碼雜湊一換，其他裝置 session 的指紋就對不上，下一次開頁面會被登出；這台裝置換上新指紋，繼續使用。
用學校 Google 登入建立的帳號原本就沒有人知道密碼，所以頁面只說明，不提供修改。
"""

# 【這個檔案有哪些功能】報告時在 Antigravity 按 Ctrl+Shift+F 搜尋編號（例如 S-06）就能找到畫面、程式、資料表三層。
#   C-01 修改密碼（/account/password）
#   C-02 備用信箱驗證（/account/backup-email/verify/<token>）
# 每個函式上方都有「┌ … 現場要改的話」說明：先看那段，再照著改。

from flask import Blueprint, abort, current_app, redirect, render_template, request, session, url_for

from app.extensions import db
from app.models import AuditLog
from app.routes.main import get_current_user, role_required
from app.services import backup_email, password_policy

account_password_bp = Blueprint("account_password", __name__)


@account_password_bp.before_request
def _closed_by_switch():
    """12-02 使用者：修改密碼收進管理員的功能開關（預設關）。關著時只有系統管理員能用，其他人看到「此功能目前未開放」。"""
    from app.services import feature_switches
    if not feature_switches.password_change_open(get_current_user()):
        # 12-28 攻擊測試 X-07：沒登入的人先擋（401，和其他要登入的頁一樣），不先顯示「未開放」。
        # 備用信箱的驗證連結是從信裡點進來的，本來就不用登入，照舊。
        if get_current_user() is None and request.endpoint != "account_password.backup_email_verify":
            abort(401)
        return feature_switches.closed_response("password_change")
    return None

MAX_FAILURES = 5
FAILED_ACTION = "user.password_change_failed"
DONE_ACTIONS = ("user.password_change", "user.password_set")


def _recent_failures(user):
    """這個帳號 15 分鐘內打錯幾次「目前的密碼」（上一次改成功之後才算）。
    12-22 攻擊測試：次數原本記在瀏覽器的 cookie，重放舊 cookie 就歸零；改記在資料庫的操作紀錄。"""
    from datetime import datetime, timedelta, timezone
    since = datetime.now(timezone.utc) - timedelta(minutes=15)
    rows = AuditLog.query.filter(AuditLog.user_id == user.id, AuditLog.created_at >= since,
                                 AuditLog.action.in_((FAILED_ACTION,) + DONE_ACTIONS))
    count = 0
    for row in rows.order_by(AuditLog.created_at.asc(), AuditLog.id.asc()):
        count = count + 1 if row.action == FAILED_ACTION else 0
    return count


# 12-02 多人同時使用測試：展示站的示範帳號密碼公開、很多人同時在用。任何一位觀眾改掉密碼，
# 其他人（包含報告的人）會全部被登出，而且再也登不進來。所以經公開網址進來的人不能改示範帳號的密碼；
# 直接在伺服器電腦上開 localhost 的照常可以改（要示範修改密碼就在那裡做）。正式環境沒有 DEMO_ACCOUNTS，不受影響。
SHARED_DEMO_MESSAGE = ("這是公開的示範帳號，很多人同時在用，所以這裡不能改密碼："
                       "一改，其他正在使用的人都會被登出。")


def _shared_demo_account(user):
    from app.services.two_factor import direct_local_request
    names = {account.get("username") for account in (current_app.config.get("DEMO_ACCOUNTS") or [])}
    return user.username in names and not direct_local_request()


def _next_url(user):
    """「之後再說」與設定完成後要去的地方：歡迎頁帶來的站內路徑，不然回自己的首頁。"""
    from app.services.flow import safe_next
    target = safe_next(request.values.get("next"))  # 12-22：和登入頁用同一個檢查（原本自己寫的擋不住夾 Tab 字元的站外網址）
    if target:
        return target
    return url_for({"student": "main.student_dashboard", "teacher": "main.teacher_dashboard",
                    "staff": "main.staff_dashboard"}.get(user.role, "main.admin_dashboard"))


def _render(user, status=200, **context):
    from app.services import email_notify
    return render_template("account_password.html", user=user, rules=password_policy.rules_text(),
                           google_only=bool(user.google_sub), password_unset=user.password_unset,
                           setup_prompt=request.args.get("setup") == "1",
                           home_url=_next_url(user),
                           email_saved=request.args.get("email_saved"),
                           email_global=email_notify.globally_enabled(),
                           backup_status=request.args.get("backup"),
                           mail_ready=email_notify.smtp_ready(),
                           demo_site=bool(current_app.config.get("LOCAL_DEMO_MODE")
                                          or current_app.config.get("DEMO_ACCOUNTS")),
                           # 展示站（有 Demo 快速登入的假資料站）沒有寄信帳號時，頁面直接給確認連結，不然流程走不完
                           demo_verify_path=(backup_email.verify_path(user)
                                             if (current_app.config.get("LOCAL_DEMO_MODE")
                                                 or current_app.config.get("DEMO_ACCOUNTS"))
                                             and not email_notify.smtp_ready() and user.backup_email
                                             and not user.backup_email_verified_at else None),
                           **context), status


# ┌ 修改密碼
# │ 這是什麼：使用者打開就會看到的頁面
# │ 網址：GET /account/password
# │ 誰能用：學生、導師、科辦教職員、系統管理員（看上面的 @role_required）
# │ 畫面檔：app/templates/account_password.html
# │ 讀寫的資料表：系統設定（SystemSetting）
# │ 主要規則在：app/services/backup_email.py 的 verify_path()、app/services/email_notify.py 的 globally_enabled()、app/services/email_notify.py 的 smtp_ready()、app/services/password_policy.py 的 rules_text()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/account_password.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 C-01 修改密碼｜程式
@account_password_bp.get("/account/password")
@role_required("student", "teacher", "staff", "admin")
def password_page():
    return _render(get_current_user())


# ┌ 送出動作：處理頁面送出的資料（屬於「修改密碼」頁面上的按鈕或表單；函式名 password_change）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /account/password
# │ 誰能用：學生、導師、科辦教職員、系統管理員（看上面的 @role_required）
# │ 畫面檔：app/templates/account_password.html
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、系統設定（SystemSetting）
# │ 主要規則在：app/services/backup_email.py 的 verify_path()、app/services/email_notify.py 的 globally_enabled()、app/services/email_notify.py 的 smtp_ready()、app/services/password_policy.py 的 check()、app/services/password_policy.py 的 fingerprint()、app/services/password_policy.py 的 rules_text()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/account_password.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 C-01 修改密碼｜程式（送出動作）
@account_password_bp.post("/account/password")
@role_required("student", "teacher", "staff", "admin")
def password_change():
    user = get_current_user()
    if _recent_failures(user) >= MAX_FAILURES:
        return _render(user, 429, error="目前密碼輸入錯太多次，請 15 分鐘後再試。")
    if _shared_demo_account(user):
        return _render(user, 403, error=SHARED_DEMO_MESSAGE)
    current = request.form.get("current_password", "")
    new = request.form.get("new_password", "")
    confirm = request.form.get("confirm_password", "")
    # 2026-11-29：只用學校 Google 登入、從沒設過系統密碼的人（密碼是亂碼），不用輸入目前密碼就能設備用密碼
    if not user.password_unset and not user.check_password(current):
        db.session.add(AuditLog(user_id=user.id, action=FAILED_ACTION, ip_address=request.remote_addr))
        db.session.commit()
        return _render(user, 400, error="目前的密碼不正確。")
    problems = password_policy.check(new, user)
    if new != confirm:
        problems.append("兩次輸入的新密碼不一樣。")
    if problems:
        return _render(user, 400, problems=problems)
    first_time = user.password_unset
    user.set_password(new)
    password_policy.bump_session_version(user)  # 12-28：登入版本加一，其他裝置的舊 cookie 一併失效
    db.session.add(AuditLog(user_id=user.id, action="user.password_set" if first_time else "user.password_change",
                            ip_address=request.remote_addr))
    # 到這一行才真的存進資料庫（前面都只是準備）
    db.session.commit()
    session[password_policy.SESSION_KEY] = password_policy.fingerprint(user)  # 這台留著，其他裝置登出
    return _render(user, done=True)


# ┌ 送出動作：學生、導師自己開關電子郵件通知（站內通知照常）。（屬於「修改密碼」頁面上的按鈕或表單；函式名 email_notify_toggle）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /account/email-notify
# │ 誰能用：學生、導師（看上面的 @role_required）
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）
# │ 主要規則在：app/services/audit_service.py 的 record()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 C-01 修改密碼｜程式（送出動作）
@account_password_bp.post("/account/email-notify")
@role_required("student", "teacher")
def email_notify_toggle():
    """學生、導師自己開關電子郵件通知（站內通知照常）。"""
    from app.services import audit_service
    user = get_current_user()
    user.email_notify = request.form.get("email_notify") == "on"
    audit_service.record(user, "user.email_notify", "user", user.id, {"enabled": user.email_notify})
    # 到這一行才真的存進資料庫（前面都只是準備）
    db.session.commit()
    return redirect(url_for("account_password.password_page", email_saved=1) + "#email-notify")


# ---------- 備用信箱（11-13）：學生綁定自己的另一個信箱，用來收備審打包 ----------

# ┌ 送出動作：處理頁面送出的資料（屬於「備用信箱驗證」頁面上的按鈕或表單；函式名 backup_email_request）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /account/backup-email
# │ 誰能用：學生（看上面的 @role_required）
# │ 畫面檔：app/templates/account_password.html
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、系統設定（SystemSetting）
# │ 主要規則在：app/services/backup_email.py 的 request_binding()、app/services/backup_email.py 的 verify_path()、app/services/email_notify.py 的 globally_enabled()、app/services/email_notify.py 的 smtp_ready()、app/services/password_policy.py 的 rules_text()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/account_password.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 C-02 備用信箱驗證｜程式（送出動作）
@account_password_bp.post("/account/backup-email")
@role_required("student")
def backup_email_request():
    user = get_current_user()
    # 12-02 使用者：用沒登記的信箱也能一直寄確認信。換備用信箱要先輸入目前的密碼（別人借用登入中的電腦不能換成自己的信箱、
    # 再用忘記密碼搶帳號），而且和忘記密碼一樣限制寄送頻率（60 秒一次、一小時 5 封），不能拿系統信箱亂寄。
    # 只用 Google 登入、還沒設系統密碼的人沒有密碼可輸入，略過這一步（寄送頻率照樣限制）
    if not user.password_unset and not user.check_password(request.form.get("current_password", "")):
        return _render(user, 400, backup_error="目前的密碼不對，備用信箱沒有更換。")
    wait = backup_email.send_wait_seconds(user)
    if wait:
        return _render(user, 429, backup_error=(f"確認信寄得太頻繁，請 {wait} 秒後再試。" if wait < 3600
                                                else "這一小時已經寄了 5 封確認信，請一小時後再試。"))
    try:
        status = backup_email.request_binding(user, request.form.get("backup_email"))
    except backup_email.InvalidAddress as exc:
        db.session.rollback()
        return _render(user, 400, backup_error=str(exc))
    # 到這一行才真的存進資料庫（前面都只是準備）
    db.session.commit()
    return redirect(url_for("account_password.password_page", backup=status) + "#backup-email")


# ┌ 備用信箱驗證
# │ 這是什麼：跟著主功能走的附屬網址（下載、授權回來、進度查詢或看原檔）
# │ 網址：GET /account/backup-email/verify/<token>
# │ 誰能用：學生（看上面的 @role_required）
# │ 畫面檔：app/templates/account_password.html
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、系統設定（SystemSetting）
# │ 主要規則在：app/services/backup_email.py 的 verify()、app/services/backup_email.py 的 verify_path()、app/services/email_notify.py 的 globally_enabled()、app/services/email_notify.py 的 smtp_ready()、app/services/password_policy.py 的 rules_text()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/account_password.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 C-02 備用信箱驗證｜程式
@account_password_bp.get("/account/backup-email/verify/<token>")
@role_required("student")
def backup_email_verify(token):
    user = get_current_user()
    if not backup_email.verify(user, token):
        return _render(user, 400, backup_error="這個確認連結不能用：可能已經過期、信箱已經換過，或不是用填信箱的那個帳號登入。"
                                               "請重新填一次備用信箱。")
    # 到這一行才真的存進資料庫（前面都只是準備）
    db.session.commit()
    return redirect(url_for("account_password.password_page", backup="verified") + "#backup-email")


# ┌ 送出動作：按下「移除」類按鈕後的處理（屬於「備用信箱驗證」頁面上的按鈕或表單；函式名 backup_email_remove）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /account/backup-email/remove
# │ 誰能用：學生（看上面的 @role_required）
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）
# │ 主要規則在：app/services/backup_email.py 的 remove()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 C-02 備用信箱驗證｜程式（送出動作）
@account_password_bp.post("/account/backup-email/remove")
@role_required("student")
def backup_email_remove():
    user = get_current_user()
    backup_email.remove(user)
    # 到這一行才真的存進資料庫（前面都只是準備）
    db.session.commit()
    return redirect(url_for("account_password.password_page", backup="removed") + "#backup-email")
