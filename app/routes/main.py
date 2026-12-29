
# 【這個檔案有哪些功能】報告時在 Antigravity 按 Ctrl+Shift+F 搜尋編號（例如 S-06）就能找到畫面、程式、資料表三層。
#   A-35 管理員登入（/admin/login）
#   A-36 系統總覽（/admin/dashboard）
#   A-37 一般設定（/admin/settings）
#   A-38 管理員入口（/admin）
#   C-19 公開首頁（/）
#   C-20 系統健康檢查（/health）
#   C-21 登入（/login）
#   C-22 學校 Google 登入（/auth/google）
#   C-23 學校 Google 登入回來（/auth/google/callback）
#   C-24 個人資料蒐集告知（/privacy）
#   C-25 小助手引用的科辦文件（/school-docs/<path:name>）
#   C-26 OCR 實測結果（/ocr/acceptance）
#   C-27 操作說明（/help）
#   C-28 年級總覽（/grade-overview）
#   C-29 依身分進首頁（/dashboard/<role>）
#   F-15 教職員登入（舊網址）（/staff/login）
#   F-16 操作紀錄（/staff/activity）
#   F-17 工作台（/staff/dashboard）
#   S-11 搜尋功能與資料（/student/search）
#   S-12 首頁（我的五年）（/student/dashboard）
#   S-13 第一次登入的歡迎流程（/student/welcome）
#   S-14 學期照片（/student/photo/<int:grade>/<int:semester>）
#   T-02 工作台（/teacher/dashboard）
#   T-03 畢業門檻（/teacher/graduation）
#   T-04 學生名單（/teacher/roster）
#   T-05 目標校系（/teacher/targets）
#   T-06 學生自傳（/teacher/autobiographies）
#   T-07 實習履歷（/teacher/internship-resumes）
# 每個函式上方都有「┌ … 現場要改的話」說明：先看那段，再照著改。
import re
import hmac
from datetime import datetime, timezone
from functools import wraps
from pathlib import Path

from flask import Blueprint, abort, current_app, flash, jsonify, redirect, render_template, request, send_file, send_from_directory, session, url_for
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.extensions import db
from app.models import AuditLog, PortfolioSubmission, SourceDocument, StudentTarget, User
from app.services.gap_service import analyze_gap
from app.services.guide_service import CARD_IDS, guide_cards
from app.content.five_year_plan import CURRICULUM_SOURCE, INTERNSHIP_SOURCE
from app.services.journey_home import journey_home
from app.services import graduation_case_service, graduation_check_service, photo_service, student_rules, target_preferences
from app.services.package_service import latest_review
from app.services.teacher_scope import advised_classes, students_for_teacher
from app.content.five_year_plan import FIVE_YEAR_PLAN, NEXT_STOPS
from app.services.admission_sample import load_sample_programs
from app.services.journey_service import GRADE_LABELS, current_grade, CATEGORY_KEYS, CATEGORY_LABELS, EXPERIENCE_CATEGORIES, build_journey
from app.services import school_google_login as g_login
from app.services import check_dates as check_dates_service
from app.services import admin_guard
from app.services import staff_roles, teacher_nudge

main_bp = Blueprint("main", __name__)


def get_current_user():
    user_id = session.get("user_id")
    user = db.session.get(User, user_id) if user_id else None
    if not user or not user.is_active:
        return None
    # 改密碼後其他裝置登出（app/services/password_policy.py）：指紋對不上就清掉這個 session。
    # 上線前就登入、還沒有指紋的 session，第一次開頁面時補上。
    from app.services import password_policy
    current = password_policy.fingerprint(user)
    saved = session.get(password_policy.SESSION_KEY)
    if saved is None:
        # 12-22 攻擊測試：正常登入一定會寫入指紋；沒有指紋的 session 不是本站發的，不能補上後放行。
        # 自動化測試直接塞 user_id 模擬登入，維持原本補上的做法。
        if not current_app.testing:
            session.clear()
            return None
        session[password_policy.SESSION_KEY] = current
    elif not hmac.compare_digest(saved, current):
        session.clear()
        return None
    if user.role == "admin":
        from app.services import admin_guard
        if not admin_guard.session_ok(session):
            session.clear()
            session[admin_guard.LOGGED_OUT] = True  # 401 頁面引導回管理員登入頁
            return None
    return user


# ┌ 公開首頁
# │ 這是什麼：使用者打開就會看到的頁面
# │ 網址：GET /
# │ 畫面檔：app/templates/index.html
# │ 讀寫的資料表：公告（Announcement）、系統設定（SystemSetting）
# │ 主要規則在：app/services/announcement_service.py 的 public_list()、app/services/im_news.py 的 home_data()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/index.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 C-19 公開首頁｜程式
@main_bp.route("/")
def index():
    from app.services import announcement_service
    try:
        news = announcement_service.public_list(4)   # 2026-11-25：勾了「公開在首頁」的公告
    except SQLAlchemyError:
        db.session.rollback()
        news = []                                    # 資料庫暫時連不上時，首頁照常顯示，只是沒有公告
    from app.services import im_news
    official = im_news.home_data()   # 11-29：資管科官網最新活動，分六類；只讀本機快取，過期在背景重抓
    # 顯示畫面：app/templates/index.html
    return render_template("index.html", plan=FIVE_YEAR_PLAN, next_stops=NEXT_STOPS, news=news, official=official)


# ┌ 系統健康檢查
# │ 這是什麼：使用者打開就會看到的頁面；Expose a minimal readiness check without leaking database details.
# │ 網址：GET /health
# │ 現場要改的話：
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 C-20 系統健康檢查｜程式
@main_bp.get("/health")
def health():
    """Expose a minimal readiness check without leaking database details."""
    try:
        db.session.execute(text("SELECT 1"))
    except SQLAlchemyError:
        db.session.rollback()
        return jsonify(status="error", database="unavailable"), 503
    # 回傳資料給網頁上的 JavaScript（不是整頁畫面）
    return jsonify(status="ok", database="ok")


def _google_ready():
    """Google Cloud 三個值都設好，而且管理員沒有在「Google 登入設定」關掉。"""
    from app.services import google_workspace
    return g_login.configured(current_app.config) and google_workspace.settings()["enabled"]


# 2026-11-30 指導老師與使用者決定：所有身分共用 /login，系統依帳號角色自動分流（取代 11-10 的三頁分開）。
# 管理員專用頁 /admin/login 保留（不放公開連結）；/staff/login 是舊網址，導回 /login。
PORTALS = {
    "login": {"template": "login.html", "endpoint": "main.login"},
    "admin": {"template": "admin_login.html", "endpoint": "main.admin_login"},
}
LOGIN_ENDPOINTS = {"main.login": "login", "main.staff_login": "login", "main.admin_login": "admin"}
WRONG_PASSWORD = "帳號或密碼錯誤"


def _teacher_ids():
    from app.services import identities
    return identities.teacher_ids_subquery()


def _render_portal(portal, status=200, **context):
    from app.services.flow import safe_next
    context.setdefault("next_path", safe_next(request.values.get("next")))
    if portal == "login":
        context["admin_quick"] = _admin_quick_allowed()
    return render_template(PORTALS[portal]["template"], portal=portal, google_login_enabled=_google_ready(),
                           **context), status


def _admin_quick_allowed():
    """管理員快速登入照舊：不在允許的學校網段就不列出。資料庫暫時讀不到時也不列，登入頁照常打開。"""
    try:
        return admin_guard.ip_allowed()
    except SQLAlchemyError:
        db.session.rollback()
        return False


def retry_expired_login():
    portal = LOGIN_ENDPOINTS.get(request.endpoint)
    if portal is None or (portal == "admin" and not admin_guard.ip_allowed()):
        return None
    return _render_portal(portal, 400, error="登入頁已過期，請重新登入。")


# 12-02 使用者：帳號欄打得進中文（例如「我我燦燦燦」）。帳號只會是學號或英數字帳號（含信箱格式），其他字元先擋下並說明
ACCOUNT_PATTERN = re.compile(r"[A-Za-z0-9._@-]+")
BAD_ACCOUNT = "帳號只能打英文字母和數字（學生請填學號），不能有中文、空白或其他符號。"


def _posted_credentials():
    username = request.form.get("username", "").strip()
    user = User.query.filter_by(username=username).first() if len(username) <= 100 else None
    if user:
        # 12-22 攻擊測試：MySQL 比對帳號不分大小寫，鎖定次數卻照打進來的字算，換大小寫就能重新計數。
        # 一律改用資料庫裡的寫法去記錄與計數。
        username = user.username
    return user, username, request.form.get("password", "")


_DUMMY_HASH = None


def _password_ok(user, password, skip=False):
    """比對密碼。帳號不存在或不檢查密碼時也算一次雜湊，回應時間才不會洩漏帳號存不存在
    （12-22 攻擊測試：存在的帳號約 126 毫秒、不存在的約 14 毫秒）。"""
    if user and not skip:
        return user.check_password(password)
    global _DUMMY_HASH
    if _DUMMY_HASH is None:
        from werkzeug.security import generate_password_hash
        _DUMMY_HASH = generate_password_hash("not-a-real-password")
    from werkzeug.security import check_password_hash
    check_password_hash(_DUMMY_HASH, password or "")
    return False


def _shared_login():
    """共用登入頁：任何身分都能登入，依帳號角色分流。

    管理員帳號保留原本的保護（學校網段、錯 5 次鎖 15 分鐘、第二步驗證在 _finish_login），
    但這一頁對管理員帳號一律只回「帳號或密碼錯誤」，和不存在的帳號分不出來。
    學生與教職員不鎖帳號（2026-11-12 使用者決定：學號容易被別人知道），只擋「同一個 IP 猜太多次」。
    """
    from app.services import login_guard
    user, username, password = _posted_credentials()
    if username and not ACCOUNT_PATTERN.fullmatch(username):
        return _render_portal("login", 400, error=BAD_ACCOUNT)
    is_admin = bool(user and user.role == "admin")
    # 12-01：伺服器電腦上直接開的管理員不受鎖定（見 login_guard 開頭說明）；其他身分照舊
    local = is_admin and login_guard.server_local()
    blocked, minutes = (False, 0) if local else login_guard.ip_status()
    if blocked:
        return _render_portal("login", 429, error=login_guard.ip_locked_message(minutes))
    # 網段外或鎖定中的管理員：密碼不檢查，只記一次同 IP 的錯誤（不延長帳號鎖定）
    shut = is_admin and (not admin_guard.ip_allowed()
                         or (not local and login_guard.password_status("admin", username)[0]))
    if not _password_ok(user, password, skip=shut):
        if is_admin and not shut and local:
            login_guard.record_local_failure(username)
        elif is_admin and not shut:
            login_guard.record_password_failure("admin", username)
        else:
            login_guard.record_ip_failure(None if shut else getattr(user, "role", None), username)
        return _render_portal("login", 401, error=WRONG_PASSWORD)
    return _signed_in(user, "login")


def _admin_page_login():
    """管理員專用頁：只收管理員；其他帳號和打錯密碼一樣算一次。學校網段在 admin_login() 先擋。"""
    from app.services import login_guard
    user, username, password = _posted_credentials()
    local = login_guard.server_local()  # 12-01：伺服器電腦上直接開的不受鎖定（見 login_guard 開頭說明）
    is_locked, minutes = (False, 0) if local else login_guard.password_status("admin", username)
    if is_locked:
        return _render_portal("admin", 429, error=login_guard.locked_message(minutes))
    if not (_password_ok(user, password) and user.role == "admin"):
        if local:
            login_guard.record_local_failure(username)
            return _render_portal("admin", 401, error=WRONG_PASSWORD)
        left = login_guard.record_password_failure("admin", username)
        return _render_portal("admin", 429 if left <= 0 else 401, error=login_guard.wrong_password_message(left))
    return _signed_in(user, "admin")


def _signed_in(user, portal):
    if not user.is_active:  # 密碼對了才說明已停用，不讓人用來試哪些帳號存在
        return _render_portal(portal, 403, error="這個帳號已停用，請洽系統管理員。")
    return _finish_login(user, _render_next())


def _render_next():
    from app.services.flow import safe_next
    return safe_next(request.values.get("next"))


# ┌ 登入
# │ 這是什麼：使用者打開就會看到的頁面
# │ 網址：GET、POST /login
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、通知（Notification）、系統設定（SystemSetting）、使用者帳號（User）
# │ 主要規則在：app/services/admin_guard.py 的 ip_allowed()、app/services/feature_switches.py 的 is_enabled()、app/services/flow.py 的 safe_next()、app/services/google_workspace.py 的 settings()、app/services/login_guard.py 的 ip_locked_message()、app/services/login_guard.py 的 ip_status()……
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 C-21 登入｜程式
@main_bp.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "GET":
        return _render_portal("login")
    return _shared_login()


# ┌ 教職員登入（舊網址）
# │ 這是什麼：跟著主功能走的附屬網址（下載、授權回來、進度查詢或看原檔）；舊網址：書籤與還開著的舊分頁照樣能用。
# │ 網址：GET、POST /staff/login
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、通知（Notification）、系統設定（SystemSetting）、使用者帳號（User）
# │ 主要規則在：app/services/admin_guard.py 的 ip_allowed()、app/services/feature_switches.py 的 is_enabled()、app/services/flow.py 的 safe_next()、app/services/google_workspace.py 的 settings()、app/services/login_guard.py 的 ip_locked_message()、app/services/login_guard.py 的 ip_status()……
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 F-15 教職員登入（舊網址）｜程式
@main_bp.route("/staff/login", methods=["GET", "POST"])
def staff_login():
    """舊網址：書籤與還開著的舊分頁照樣能用。"""
    if request.method == "GET":
        # 處理完跳到「登入」（C-21）
        return redirect(url_for("main.login", next=_render_next() or None))
    return _shared_login()


# ┌ 管理員登入
# │ 這是什麼：使用者打開就會看到的頁面
# │ 網址：GET、POST /admin/login
# │ 畫面檔：app/templates/admin_login.html
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、通知（Notification）、系統設定（SystemSetting）、使用者帳號（User）
# │ 主要規則在：app/services/admin_guard.py 的 ip_allowed()、app/services/feature_switches.py 的 is_enabled()、app/services/flow.py 的 safe_next()、app/services/google_workspace.py 的 settings()、app/services/login_guard.py 的 locked_message()、app/services/login_guard.py 的 password_status()……
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/admin_login.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 A-35 管理員登入｜程式
@main_bp.route("/admin/login", methods=["GET", "POST"])
def admin_login():
    from app.services import admin_guard
    if not admin_guard.ip_allowed():
        return render_template("admin_login.html", portal="admin", blocked=True), 403
    if request.method == "GET":
        return _render_portal("admin")
    return _admin_page_login()


# ┌ 送出動作：按下「儲存」類按鈕後的處理（屬於「管理員登入」頁面上的按鈕或表單；函式名 save_login_security）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /admin/login-security
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、系統設定（SystemSetting）、使用者帳號（User）
# │ 主要規則在：app/services/admin_guard.py 的 save_networks()、app/services/admin_guard.py 的 session_ok()、app/services/password_policy.py 的 fingerprint()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 A-35 管理員登入｜程式（送出動作）
@main_bp.post("/admin/login-security")
def save_login_security():
    from app.services import admin_guard, page_notice
    user = get_current_user()
    if not user:
        # 中斷並顯示錯誤代碼 401
        abort(401)
    if user.role != "admin":
        # 沒有權限就擋下來，顯示「沒有權限」（403）
        abort(403)
    try:
        message = admin_guard.save_networks(user, request.form.get("networks", ""))
    except ValueError as error:
        db.session.rollback()
        page_notice.put("admin_settings", login_security_error=str(error))  # 12-28 A-18：提示不放網址
        return redirect(url_for("main.admin_settings") + "#login-security")
    page_notice.put("admin_settings", login_security_message=message)
    return redirect(url_for("main.admin_settings") + "#login-security")


# ┌ 送出動作：管理員全域開關電子郵件通知（關掉後只剩站內通知）。（屬於「管理員登入」頁面上的按鈕或表單；函式名 save_email_notify）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /admin/email-notify
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、系統設定（SystemSetting）、使用者帳號（User）
# │ 主要規則在：app/services/admin_guard.py 的 session_ok()、app/services/email_notify.py 的 set_globally_enabled()、app/services/password_policy.py 的 fingerprint()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 A-35 管理員登入｜程式（送出動作）
@main_bp.post("/admin/email-notify")
def save_email_notify():
    """管理員全域開關電子郵件通知（關掉後只剩站內通知）。"""
    from app.services import email_notify
    user = get_current_user()
    if not user:
        # 中斷並顯示錯誤代碼 401
        abort(401)
    if user.role != "admin":
        # 沒有權限就擋下來，顯示「沒有權限」（403）
        abort(403)
    email_notify.set_globally_enabled(request.form.get("enabled") == "on", user)
    # 到這一行才真的存進資料庫（前面都只是準備）
    db.session.commit()
    return redirect(url_for("main.admin_settings") + "#email-notify")


def _finish_login(user, next_path=None):
    """帳號密碼或學校 Google 驗證成功後：要雙重驗證的人先到第二步（app/routes/two_factor.py），還不算登入。"""
    from app.routes import two_factor as second_step
    from app.services import feature_switches
    # 管理員一定要第二步驗證（11-10 決定）。示範站其他角色不要（11-18 決定），
    # 但管理員從 11-28 起示範站也要：示範站密碼公開，風險評鑑 R1 是 9 分（docs/01_正式規格/正式報告書/資安管理_ISO27001/）
    admin_must = user.role == "admin" and current_app.config.get("ADMIN_TWO_FACTOR_REQUIRED", True)
    # 2026-11-25 使用者決定：「功能開關」隱藏雙重驗證時，登入不再要求六位數（金鑰與備用碼保留）。
    # 11-28 起管理員例外：開關預設隱藏，又是管理員自己能關，不能拿來跳過管理員的第二步
    if not feature_switches.is_enabled("two_factor") and not admin_must:
        return _complete_login(user, next_path)
    if user.role in ("student", "teacher", "staff", "admin") and (admin_must or second_step.needs_second_step(user)):
        return second_step.start(user, next_path)
    return _complete_login(user, next_path)


def _complete_login(user, next_path=None):
    from app.services import feature_switches, password_policy
    session.clear()
    session["user_id"] = user.id
    session[password_policy.SESSION_KEY] = password_policy.fingerprint(user)
    if user.role == "admin":
        import time
        from app.services import admin_guard
        session[admin_guard.LAST_SEEN] = time.time()
    destinations = {
        "student": "main.student_dashboard",
        "teacher": "main.teacher_dashboard",
        "staff": "main.staff_dashboard",
        "admin": "main.admin_dashboard",
    }
    endpoint = destinations.get(user.role)
    if not endpoint:
        session.clear()
        return _render_portal("login", 403, error="此帳號尚未設定可用角色")
    # 每次登入都記（規格 M11）；學生首頁也用 student.login 判斷是不是很久沒來（「好久不見」那一幕）
    action = "student.login" if user.role == "student" else "user.login"
    db.session.add(AuditLog(user_id=user.id, action=action, ip_address=request.remote_addr))
    from app.services import prospectus_notice  # 12-02：116 簡章未公告、暫用 115 的說明寫進鈴鐺通知（只通知一次）
    prospectus_notice.ensure_for(user)
    db.session.commit()
    if next_path and not _may_open(user, next_path):
        next_path = None
    if user.role == "student" and not next_path and not _welcome_done(user):
        return redirect(url_for("main.student_welcome"))
    if (user.password_unset and user.role != "admin" and not next_path
            and feature_switches.is_enabled("backup_password_prompt")  # 12-02：管理員可在功能開關關掉這個提醒
            and feature_switches.is_enabled("password_change")):  # 修改密碼頁沒開放就不帶過去
        # 2026-11-29：只用 Google 登入、還沒有系統密碼的人，登入後先請他設一組備用密碼（可以按「之後再說」）
        return redirect(url_for("account_password.password_page", setup=1))
    return redirect(next_path or url_for(endpoint))  # 被登出前想看的頁面；權限照樣由那一頁檢查


# ┌ 學校 Google 登入
# │ 這是什麼：使用者打開就會看到的頁面
# │ 網址：GET /auth/google
# │ 讀寫的資料表：系統設定（SystemSetting）
# │ 主要規則在：app/services/flow.py 的 safe_next()、app/services/google_workspace.py 的 settings()、app/services/school_google_login.py 的 authorization_url()、app/services/school_google_login.py 的 configured()、app/services/school_google_login.py 的 new_state()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 C-22 學校 Google 登入｜程式
@main_bp.get("/auth/google")
def google_login():
    from app.services.flow import safe_next
    if not _google_ready():
        # 找不到這筆資料，顯示「找不到」（404）
        abort(404)
    session.clear()
    session["google_login_state"] = g_login.new_state()
    session["google_login_next"] = safe_next(request.args.get("next"))
    # 不問身分：hd="*" 讓學生與教職員兩個學校網域的帳號都能選，回來後依信箱判斷（網域仍由 resolve 驗證）
    return redirect(g_login.authorization_url(current_app.config, session["google_login_state"], "*"))


# ┌ 學校 Google 登入回來
# │ 這是什麼：跟著主功能走的附屬網址（下載、授權回來、進度查詢或看原檔）
# │ 網址：GET /auth/google/callback
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、通知（Notification）、學生基本資料（StudentProfile）、系統設定（SystemSetting）、使用者帳號（User）
# │ 主要規則在：app/services/admin_guard.py 的 ip_allowed()、app/services/feature_switches.py 的 is_enabled()、app/services/flow.py 的 safe_next()、app/services/google_workspace.py 的 resolve()、app/services/google_workspace.py 的 settings()、app/services/password_policy.py 的 fingerprint()……
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 C-23 學校 Google 登入回來｜程式
@main_bp.get("/auth/google/callback")
def google_login_callback():
    expected = session.pop("google_login_state", None)
    next_path = session.pop("google_login_next", None)
    if not expected or request.args.get("state") != expected:
        enabled = _google_ready()
        message = ("請從登入頁按「使用學校 Google 帳號登入」重新開始。"
                   if enabled else "學校 Google 登入尚未設定，請先完成 Google Cloud 設定。")
        return _render_portal("login", 400, error=message, next_path=None)
    if request.args.get("error") or not request.args.get("code"):
        return _render_portal("login", 403, error="未完成 Google 登入，請重試。", next_path=None)
    try:
        claims = g_login.client_for(current_app).verify_code(request.args["code"])
    except g_login.GoogleLoginError as error:
        # 畫面只給固定提示；伺服器紀錄留下真正原因（不含權杖），之後才查得出是哪一步失敗
        cause = error.__cause__
        current_app.logger.warning("學校 Google 登入驗證失敗：%s：%s", type(cause).__name__ if cause else "GoogleLoginError",
                                   str(cause or error)[:300])
        return _render_portal("login", 403, error="Google 登入驗證失敗，請重試。", next_path=None)
    from app.services import google_workspace
    name = claims.get("name") if isinstance(claims, dict) else None
    if isinstance(name, str):
        name = " ".join(name.split())
        if not (name and len(name) <= 100 and name.isprintable()):
            name = None
    else:
        name = None
    if name:
        # 學校 Google 帳號的名稱是「姓名＋學號」（例如 王小明111534105），系統只留姓名
        import re
        cleaned = re.sub(r"^[\s(（\[【]*\d{6,}[\s)）\]】\-_]*|[\s\-_]*[(（\[【]?\d{6,}[)）\]】]?\s*$", "", name).strip()
        name = cleaned or name
    # 規則見 services/google_workspace.py：學生第一次登入自動建帳號，教職員只限管理員建好的帳號
    user, message = google_workspace.resolve(claims, name)
    if user is not None and user.role == "admin":  # 管理員不能用 Google，只能用帳號密碼（再加第二步驗證）
        user, message = None, "這個 Google 帳號不能用來登入。"
    if user is None:
        db.session.rollback()
        return _render_portal("login", 403, error=message, next_path=None)
    if name:
        user.display_name = name
    return _finish_login(user, next_path)


# ┌ 送出動作：按下「登出」類按鈕後的處理（屬於「登入」頁面上的按鈕或表單；函式名 logout）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /logout
# │ 現場要改的話：
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 C-21 登入｜程式（送出動作）
@main_bp.post("/logout")
def logout():
    # 2026-12-28：登出時把登入版本加一，被記下來的舊 cookie 不能再用（同帳號其他裝置也會一起登出）。
    # 只有目前真的登入中才加，過期或無效的 session 按登出不會影響別人。
    # 登入頁公開的示範帳號是大家共用的：一個人登出，不把其他正在用的人一起登出。正式環境沒有 DEMO_ACCOUNTS，不受影響。
    user = get_current_user()
    shared = {item.get("username") for item in current_app.config.get("DEMO_ACCOUNTS") or [] if item.get("password")}
    if user is not None and user.username not in shared:
        from app.services import password_policy
        try:
            password_policy.bump_session_version(user)
            db.session.commit()
        except SQLAlchemyError:  # 資料庫一時存不進去：這台照樣要登得出去，不能停在錯誤頁
            db.session.rollback()
            current_app.logger.warning("登出時沒有存到登入版本", exc_info=True)
    session.clear()
    # 處理完跳到「登入」（C-21）
    return redirect(url_for("main.login"))


def role_required(*allowed_roles):
    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            user = get_current_user()
            if not user:
                abort(401)
            if user.role not in allowed_roles:
                abort(403)
            return view(*args, **kwargs)

        wrapped.allowed_roles = allowed_roles  # 登入後要回去的頁面先用這個判斷能不能開（_may_open）
        return wrapped

    return decorator


def _may_open(user, path):
    """12-02 使用者：管理員頁被登出後，改用學生帳號登入，又被帶回管理員頁看到「沒有權限」。
    登入後要回去的頁面，這個身分不能看就不回去（回自己的首頁）；查不到是哪一頁時照舊放行，權限仍由那一頁檢查。"""
    from urllib.parse import urlsplit
    from werkzeug.exceptions import HTTPException
    try:
        endpoint, _ = current_app.url_map.bind("").match(urlsplit(path).path, method="GET")
    except HTTPException:
        return True
    roles = getattr(current_app.view_functions.get(endpoint), "allowed_roles", None)
    return not roles or user.role in roles


# ┌ 個人資料蒐集告知
# │ 這是什麼：使用者打開就會看到的頁面；個人資料蒐集告知（公開頁）。機關名稱、保存期間、聯絡窗口可在 .env 設定，學校上線前要改成正式內容。
# │ 網址：GET /privacy
# │ 畫面檔：app/templates/privacy.html
# │ 讀寫的資料表：系統設定（SystemSetting）、使用者帳號（User）
# │ 主要規則在：app/services/admin_guard.py 的 session_ok()、app/services/password_policy.py 的 fingerprint()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/privacy.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 C-24 個人資料蒐集告知｜程式
@main_bp.get("/privacy")
def privacy():
    """個人資料蒐集告知（公開頁）。機關名稱、保存期間、聯絡窗口可在 .env 設定，學校上線前要改成正式內容。"""
    cfg = current_app.config
    # 顯示畫面：app/templates/privacy.html
    return render_template(
        "privacy.html", user=get_current_user(),
        org_name=cfg.get("PRIVACY_ORG_NAME") or "【學校名稱】資訊管理科",
        retention=cfg.get("PRIVACY_RETENTION") or "【5 年，請依學校規定填寫】",
        contact=cfg.get("PRIVACY_CONTACT") or "【科辦公室電話與信箱，請學校填寫】",
        updated=cfg.get("PRIVACY_UPDATED") or "2026-11-26",
    )


# ┌ 小助手引用的科辦文件
# │ 這是什麼：使用者打開就會看到的頁面；小助手引用的科辦原檔（school/Documents/ 的 PDF，沒有公開網址）：登入後才看得到，只開知識庫列出的檔案。
# │ 網址：GET /school-docs/<path:name>
# │ 誰能用：學生、導師、科辦教職員、系統管理員（看上面的 @role_required）
# │ 讀寫的資料表：系統設定（SystemSetting）、使用者帳號（User）
# │ 主要規則在：app/services/admin_guard.py 的 session_ok()、app/services/knowledge_service.py 的 school_doc_files()、app/services/password_policy.py 的 fingerprint()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 C-25 小助手引用的科辦文件｜程式
@main_bp.get("/school-docs/<path:name>")
@role_required("student", "teacher", "staff", "admin")
def school_doc(name):
    """小助手引用的科辦原檔（school/Documents/ 的 PDF，沒有公開網址）：登入後才看得到，只開知識庫列出的檔案。"""
    from app.services.knowledge_service import school_doc_files
    if name not in school_doc_files():
        # 找不到這筆資料，顯示「找不到」（404）
        abort(404)
    folder = Path(current_app.root_path).parent / "school" / "Documents"
    # 把檔案傳給使用者下載或顯示；download_name= 後面是下載時的檔名
    return send_from_directory(folder, name, mimetype="application/pdf")


# ┌ 搜尋功能與資料
# │ 這是什麼：使用者打開就會看到的頁面
# │ 網址：GET /student/search
# │ 誰能用：學生（看上面的 @role_required）
# │ 畫面檔：app/templates/student_search.html
# │ 讀寫的資料表：證照成果（CredentialRecord）、課程與成績紀錄（LearningCourseRecord）、學習歷程成果（Portfolio）、學生升學目標（StudentTarget）、系統設定（SystemSetting）、使用者帳號（User）
# │ 主要規則在：app/services/admin_guard.py 的 session_ok()、app/services/password_policy.py 的 fingerprint()、app/services/staff_nav.py 的 student_nav_groups()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/student_search.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 S-11 搜尋功能與資料｜程式
@main_bp.get("/student/search")
@role_required("student")
def student_search():
    from app.models import LearningCourseRecord, CredentialRecord, Portfolio
    user = get_current_user()
    q = request.args.get("q", "").strip()[:60]
    kind = request.args.get("kind", "")
    kinds = {"": "全部類型", "功能": "功能", "成績": "成績", "證照": "證照", "經歷": "經歷", "目標校系": "目標校系"}
    if kind not in kinds:
        kind = ""
    results = []
    entries = [("我的五年", "main.student_dashboard"), ("成績單 上傳成績", "student.learning_profile"),
               ("證照", "student.learning_profile_credentials"), ("活動與學校獎懲", "student.portfolio_list"),
               ("畢業門檻", "student.graduation_check"), ("目標校系 備審", "student.target_list"),
               ("我的待辦", "agent_plan.issues")]
    # 11-29：「功能」也搜得到側欄上的每一頁，並加上學生常打的別名（例如打「缺曠」「請假」找到「缺曠記錄」）
    from app.services.staff_nav import student_nav_groups
    aliases = {"缺曠記錄": "缺曠 請假 曠課 出缺席 匯入缺曠", "匯入獎懲": "獎懲 嘉獎 記功 小功 大功", "競賽／獎狀": "比賽 獎狀 競賽",
               "幹部、社團、志工服務": "幹部 社團 志工 服務", "作品集": "作品 專題作品", "二技": "四技二專 甄選 二技",
               "插大": "轉學考 插大", "地圖找學校": "地圖 學校 位置", "推薦排序": "推薦 排序 志願", "升學路線比較": "路線 比較 統測",
               "升學時程": "時程 日期 報名 截止 行事曆 月曆 日曆 行程 我的行程", "插大準備": "準備 讀書計畫", "各校備審進度": "備審 備審資料 學習歷程 打包 缺件",
               "備審 A4 與自傳": "自傳 備審 A4 讀書計畫 自我介紹", "實習履歷": "實習 履歷", "我的檔案": "檔案 資料 成績單 證照 上傳",
               "首頁（我的五年）": "首頁 我的五年", "畢業門檻": "畢業 學分 門檻"}
    seen = set()
    nav_entries = []
    for _group, _icon, items in student_nav_groups(user):
        for label, href, _icon2 in items:
            if href not in seen:
                seen.add(href)
                nav_entries.append((label, href, aliases.get(label, "")))
    for title, endpoint in entries:
        href = url_for(endpoint)
        if href not in seen:
            seen.add(href)
            nav_entries.append((title.split(" ")[0], href, title))
    # 12-02 走查（清單第 23 項）：搜「密碼」「小助手」「說明」也要找得到（這些不在側欄，在帳號選單或右下角）
    from app.services import feature_switches as _switches
    for title, href, extra in (
        *([("修改密碼", url_for("account_password.password_page"), "密碼 帳號 帳號設定 備用信箱 電子郵件 email 通知信")]
          if _switches.password_change_open(get_current_user()) else []),  # 12-02：功能開關關著時搜尋也不列
        ("問小助手", "#ask-assistant", "小助手 助手 AI 問問題 聊天 機器人"),
        ("操作說明", url_for("main.help_page"), "說明 怎麼用 教學 幫助 導覽 help"),
        ("通知", url_for("graduation.notifications"), "通知 訊息 提醒"),
        ("回報問題", url_for("feedback.page"), "回報 問題 錯誤 反映 意見"),
        ("系統更新", url_for("system_updates.page"), "更新 公告 修好 改版 測試"),
    ):
        if href not in seen:
            seen.add(href)
            nav_entries.append((title, href, extra))
    type_words = {"成績": ("成績", "成績單", "課程", "科目"), "證照": ("證照", "檢定", "證書"), "經歷": ("經歷", "活動")}
    if q:
        needle = q.casefold()
        for title, href, extra in nav_entries:
            if needle in title.casefold() or needle in extra.casefold():
                results.append(("功能", title, href))
        for model, field, label, endpoint in [
            (LearningCourseRecord, LearningCourseRecord.course_name, "成績", "student.learning_profile"),
            (CredentialRecord, CredentialRecord.credential_name, "證照", "student.learning_profile_credentials"),
            (Portfolio, Portfolio.title, "經歷", "student.portfolio_list"),
        ]:
            query = model.query.filter(model.student_id == user.id)
            # 12-01 深度實測第 19 項：打「證照」「成績」這種類別名稱，要列出自己的那一類資料（原本只比對名稱，6 張證照一張都找不到）
            if q not in type_words.get(label, ()):
                query = query.filter(field.contains(q, autoescape=True))
            if model is Portfolio:
                query = query.filter(Portfolio.deleted_at.is_(None))
            results.extend((label, getattr(row, field.key), url_for(endpoint)) for row in query.limit(20).all())
    if q:
        # 12-01 深度實測第 19 項：搜「北商」「資管」找不到自己選的目標校系；學校常見簡稱也認得
        from app.services.assistant_service import SCHOOL_ALIASES
        words = [q] + [full for short, full in SCHOOL_ALIASES.items() if short in q]
        for target in StudentTarget.query.filter_by(student_id=user.id).order_by(StudentTarget.selected_at).all():
            program = target.program
            if not program:
                continue
            name = f"{program.school_name} {program.department_name}"
            if q in ("目標", "目標校系", "校系", "志願") or any(word.casefold() in name.casefold() for word in words):
                results.append(("目標校系", ("收藏：" if target.is_favorite else "") + name,
                                url_for("student.target_gap", program_id=program.id)))
    # 12-02 篩選連動：先找全部類型、算每一類幾筆，再依選的類型篩；選的類型 0 筆但其他類型有結果時說明並給連結
    kind_counts = {key: sum(1 for row in results if row[0] == key) for key in kinds if key}
    kind_counts[""] = len(results)
    if kind:
        results = [row for row in results if row[0] == kind]
    if request.args.get("format") == "json":
        # 回傳資料給網頁上的 JavaScript（不是整頁畫面）
        return jsonify(results=results)
    # 11-29：結果頁把打到的字標亮（先轉義再包 <mark>，不讓資料裡的字變成網頁程式）
    from markupsafe import Markup, escape

    def _mark(text):
        text = str(text)
        i = text.casefold().find(q.casefold()) if q else -1
        if i < 0:
            return escape(text)
        return escape(text[:i]) + Markup("<mark>") + escape(text[i:i + len(q)]) + Markup("</mark>") + escape(text[i + len(q):])

    shown = [(k, _mark(title), href) for k, title, href in results]
    # 顯示畫面：app/templates/student_search.html
    return render_template("student_search.html", user=user, q=q, results=shown, kind=kind, kinds=kinds, kind_counts=kind_counts)


# ┌ 首頁（我的五年）
# │ 這是什麼：使用者打開就會看到的頁面
# │ 網址：GET /student/dashboard
# │ 誰能用：學生（看上面的 @role_required）
# │ 畫面檔：app/templates/student_home.html
# │ 讀寫的資料表：招生規則版本（AdmissionProgram）、操作稽核紀錄（AuditLog）、證照成果（CredentialRecord）、課程與成績紀錄（LearningCourseRecord）、學習歷程產出（LearningProfileOutput）、通知（Notification）、備審審查紀錄（PackageReview）、學習歷程成果（Portfolio）、原始文件（SourceDocument）、學生升學目標（StudentTarget）……
# │ 主要規則在：app/services/admin_guard.py 的 session_ok()、app/services/feature_switches.py 的 is_enabled()、app/services/gap_service.py 的 analyze_gap()、app/services/guide_service.py 的 guide_cards()、app/services/im_news.py 的 year_details()、app/services/journey_home.py 的 journey_home()……
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/student_home.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 S-12 首頁（我的五年）｜程式
@main_bp.get("/student/dashboard")
@role_required("student")
def student_dashboard():
    user = get_current_user()
    from app.services import feature_switches
    journey = build_journey(user, include_evidence=not feature_switches.is_enabled("my_data_overview"))  # 只有開關關閉、首頁還要顯示資料夾時才載入佐證
    targets = [
        {"program": target.program, "readiness": analyze_gap(user, target.program, journey)["readiness"]}
        # 12-02 夜：照志願序排（和志願序頁、導師端同一個順序），原本照加入時間排；收藏不算
        for target, _rank in target_preferences.display_rows(user)
    ]
    home = journey_home(user, journey)
    semester = photo_service.current_semester()
    photo = photo_service.photo_path(user.id, home["grade"], semester)
    photo_url = (url_for("main.semester_photo", grade=home["grade"], semester=semester, v=int(photo.stat().st_mtime))
                 if photo.is_file() else None)
    show_return = bool(home["away_days"]) and not session.get("return_seen")
    if show_return:
        session["return_seen"] = True  # 同一次登入只播一次
    # 顯示畫面：app/templates/student_home.html
    return render_template(
        "student_home.html",
        user=user,
        journey=journey,
        home=home,
        autobiography_note=student_rules.review_open_note(user),
        show_return=show_return,
        photo_url=photo_url,
        semester_label="上學期" if semester == 1 else "下學期",
        targets=targets,
        category_keys=CATEGORY_KEYS,
        category_labels=CATEGORY_LABELS,
        experience_categories=EXPERIENCE_CATEGORIES,
        source_documents=SourceDocument.query.filter_by(owner_id=user.id).all(),
        guide=guide_cards(user, session.get("guide_snooze")),
        teacher_nudges=teacher_nudge.unread_for_student(user),
        plan_sources=[CURRICULUM_SOURCE, INTERNSHIP_SOURCE],
        year_details=_year_details(),
    )


def _year_details():
    """規劃卡點開的細節（課程檢核、實習與專題流程）；只讀官網公告本機快取，讀不到就不放。"""
    from app.content.five_year_plan import SCHOOL_YEAR_PLAN
    from app.services import im_news
    try:
        return im_news.year_details(SCHOOL_YEAR_PLAN)
    except Exception:
        return {}


def _welcome_done(user):
    return AuditLog.query.filter_by(user_id=user.id, action="student.welcome_done").first() is not None


# ┌ 第一次登入的歡迎流程
# │ 這是什麼：使用者打開就會看到的頁面；第一次登入的歡迎流程：一次一個畫面，像手機或電腦的開機設定。
# │ 網址：GET /student/welcome
# │ 誰能用：學生（看上面的 @role_required）
# │ 畫面檔：app/templates/student_welcome.html
# │ 讀寫的資料表：系統設定（SystemSetting）、使用者帳號（User）
# │ 主要規則在：app/services/admin_guard.py 的 session_ok()、app/services/admission_sample.py 的 load_sample_programs()、app/services/journey_service.py 的 current_grade()、app/services/password_policy.py 的 fingerprint()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/student_welcome.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 S-13 第一次登入的歡迎流程｜程式
@main_bp.get("/student/welcome")
@role_required("student")
def student_welcome():
    """第一次登入的歡迎流程：一次一個畫面，像手機或電腦的開機設定。"""
    user = get_current_user()
    profile = user.student_profile
    grade = current_grade(profile.admission_year if profile else None)
    # 顯示畫面：app/templates/student_welcome.html
    return render_template(
        "student_welcome.html",
        user=user,
        grade_label=GRADE_LABELS.get(grade),
        grade=grade,
        schools=load_sample_programs()[:1],
        plan=FIVE_YEAR_PLAN,
    )


# ┌ 送出動作：處理頁面送出的資料（屬於「第一次登入的歡迎流程」頁面上的按鈕或表單；函式名 student_welcome_done）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /student/welcome/done
# │ 誰能用：學生（看上面的 @role_required）
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、系統設定（SystemSetting）、使用者帳號（User）
# │ 主要規則在：app/services/admin_guard.py 的 session_ok()、app/services/password_policy.py 的 fingerprint()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 S-13 第一次登入的歡迎流程｜程式（送出動作）
@main_bp.post("/student/welcome/done")
@role_required("student")
def student_welcome_done():
    user = get_current_user()
    if not _welcome_done(user):
        db.session.add(AuditLog(user_id=user.id, action="student.welcome_done", ip_address=request.remote_addr))
        # 到這一行才真的存進資料庫（前面都只是準備）
        db.session.commit()
    destinations = {
        "upload": "student.learning_profile_upload_page",
        "activity": "student.portfolio_new",
        "schools": "student.target_list",
    }
    choice = request.form.get("to", "")
    endpoint = destinations.get(choice, "main.student_dashboard")
    if choice == "schools":
        # 11-27 指導老師：一進來先認識二技的學校 → 直接開二技校系頁，並播放那一頁的導覽（?tour=1）
        target = url_for(endpoint, track="twotech", tour=1)
    else:
        target = url_for(endpoint, category="activity") if choice == "activity" else url_for(endpoint)
    from app.services import feature_switches  # 12-02：管理員可在功能開關關掉這個提醒
    if (user.password_unset and feature_switches.is_enabled("backup_password_prompt")
            and feature_switches.is_enabled("password_change")):  # 修改密碼頁沒開放就不帶過去
        # 2026-11-29 使用者：第一次登入看完歡迎頁，接著請他設備用密碼；設好或按「之後再說」再去原本選的地方
        return redirect(url_for("account_password.password_page", setup=1, next=target))
    return redirect(target)


# ┌ OCR 實測結果
# │ 這是什麼：使用者打開就會看到的頁面；OCR 實測結果：逐欄對照原圖的驗收紀錄。內容在 app/content/ocr_acceptance.py。
# │ 網址：GET /ocr/acceptance
# │ 誰能用：學生、導師、科辦教職員、系統管理員（看上面的 @role_required）
# │ 畫面檔：app/templates/ocr_acceptance.html
# │ 讀寫的資料表：系統設定（SystemSetting）、使用者帳號（User）
# │ 主要規則在：app/services/admin_guard.py 的 session_ok()、app/services/password_policy.py 的 fingerprint()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/ocr_acceptance.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 C-26 OCR 實測結果｜程式
@main_bp.get("/ocr/acceptance")
@role_required("student", "teacher", "staff", "admin")
def ocr_acceptance():
    """OCR 實測結果：逐欄對照原圖的驗收紀錄。內容在 app/content/ocr_acceptance.py。"""
    from app.content.ocr_acceptance import ACCEPTANCE
    # 顯示畫面：app/templates/ocr_acceptance.html
    return render_template("ocr_acceptance.html", user=get_current_user(), data=ACCEPTANCE)


# ┌ 操作說明
# │ 這是什麼：使用者打開就會看到的頁面；❓ 怎麼操作：常見問題（不用 AI、不花額度）。內容在 app/content/help.py。
# │ 網址：GET /help
# │ 誰能用：學生、導師、科辦教職員、系統管理員（看上面的 @role_required）
# │ 畫面檔：app/templates/help.html
# │ 讀寫的資料表：系統設定（SystemSetting）、使用者帳號（User）
# │ 主要規則在：app/services/admin_guard.py 的 session_ok()、app/services/password_policy.py 的 fingerprint()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/help.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 C-27 操作說明｜程式
@main_bp.get("/help")
@role_required("student", "teacher", "staff", "admin")
def help_page():
    """❓ 怎麼操作：常見問題（不用 AI、不花額度）。內容在 app/content/help.py。"""
    from app.content.help import HELP
    user = get_current_user()
    tour_routes = {
        "student": ("student-dashboard", "main.student_dashboard"),
        "teacher": ("teacher-dashboard", "main.teacher_dashboard"),
        "staff": ("staff-dashboard", "main.staff_dashboard"),
        "admin": ("admin-dashboard", "main.admin_dashboard"),
    }
    tour_page, tour_endpoint = tour_routes[user.role]
    sections = HELP.get(user.role, HELP["student"])
    # 顯示畫面：app/templates/help.html
    return render_template("help.html", user=user, sections=sections,
                           tour_page=tour_page, tour_url=url_for(tour_endpoint, tour=1))


# ┌ 送出動作：上傳這學期最快樂的照片，當成首頁拼圖的圖。只有本人看得到。（屬於「學期照片」頁面上的按鈕或表單；函式名 semester_photo_upload）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /student/photo
# │ 誰能用：學生（看上面的 @role_required）
# │ 讀寫的資料表：系統設定（SystemSetting）、使用者帳號（User）
# │ 主要規則在：app/services/admin_guard.py 的 session_ok()、app/services/journey_service.py 的 current_grade()、app/services/password_policy.py 的 fingerprint()、app/services/photo_service.py 的 current_semester()、app/services/photo_service.py 的 save_photo()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 S-14 學期照片｜程式（送出動作）
@main_bp.post("/student/photo")
@role_required("student")
def semester_photo_upload():
    """上傳這學期最快樂的照片，當成首頁拼圖的圖。只有本人看得到。"""
    user = get_current_user()
    upload = request.files.get("photo")
    if not upload or not upload.filename:
        # 送來的資料格式不對，顯示錯誤（400）
        abort(400)
    from app.services.journey_service import current_grade
    grade = current_grade(user.student_profile.admission_year if user.student_profile else None) or 1
    try:
        photo_service.save_photo(user.id, grade, photo_service.current_semester(), upload.stream)
    except ValueError as error:
        # 12-01 走查：原本回一行純文字白頁；改用全站「資料沒有存」頁（有版面、有回上一頁），狀態碼與原因文字不變
        abort(400, description=str(error))
    # 12-01 走查：拼圖桌平常收著，跳回來看不出有沒有換成功 → 頁首說清楚
    flash("已換上這學期的照片（只有你看得到）。拼好拼圖時，整張圖就是這張照片。")
    return redirect(url_for("main.student_dashboard") + "#puzzle-title")


# ┌ 學期照片
# │ 這是什麼：使用者打開就會看到的頁面
# │ 網址：GET /student/photo/<int:grade>/<int:semester>
# │ 誰能用：學生（看上面的 @role_required）
# │ 讀寫的資料表：系統設定（SystemSetting）、使用者帳號（User）
# │ 主要規則在：app/services/admin_guard.py 的 session_ok()、app/services/password_policy.py 的 fingerprint()、app/services/photo_service.py 的 photo_path()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 S-14 學期照片｜程式
@main_bp.get("/student/photo/<int:grade>/<int:semester>")
@role_required("student")
def semester_photo(grade, semester):
    path = photo_service.photo_path(get_current_user().id, grade, semester)
    if semester not in (1, 2) or not path.is_file():
        # 找不到這筆資料，顯示「找不到」（404）
        abort(404)
    response = send_file(path, mimetype="image/jpeg")
    response.headers["Cache-Control"] = "no-store"  # 共用電腦登出後，按上一頁也不會留下照片（會議室 GPT #10）
    return response


# ┌ 送出動作：引導卡片「稍後再說」：記在工作階段裡，隔一天再出現。（屬於「搜尋功能與資料」頁面上的按鈕或表單；函式名 guide_snooze）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /student/guide/snooze
# │ 誰能用：學生（看上面的 @role_required）
# │ 讀寫的資料表：系統設定（SystemSetting）、使用者帳號（User）
# │ 主要規則在：app/services/admin_guard.py 的 session_ok()、app/services/password_policy.py 的 fingerprint()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 S-11 搜尋功能與資料｜程式（送出動作）
@main_bp.post("/student/guide/snooze")
@role_required("student")
def guide_snooze():
    """引導卡片「稍後再說」：記在工作階段裡，隔一天再出現。"""
    card = request.form.get("card", "")
    if card not in CARD_IDS:
        # 送來的資料格式不對，顯示錯誤（400）
        abort(400)
    snoozed = dict(session.get("guide_snooze") or {})
    snoozed[card] = datetime.now(timezone.utc).isoformat()
    session["guide_snooze"] = snoozed
    if request.headers.get("X-Requested-With") == "fetch":
        return "", 204
    # 處理完跳到「首頁（我的五年）」（S-12）
    return redirect(url_for("main.student_dashboard"))


def _teacher_class_view():
    """導師四個頁面（工作台、畢業門檻、學生名單、目標校系）共用：班級篩選與整理好的各列資料。"""
    from app.services.filter_guard import class_grade_order
    user = get_current_user()
    classes = sorted(advised_classes(user), key=class_grade_order)  # 12-02：依年級排，不照字面排
    selected_class = request.args.get("class_name", "").strip()
    if selected_class and selected_class not in classes:
        # 12-02 第二輪防呆（N7）：查看頁帶了不是自己的班，原本整頁 400「資料沒有存」看不懂；改成忽略篩選、顯示全部並說明
        from flask import flash
        flash("找不到這個班級（或不是您帶的班），已改成顯示您帶的全部學生。", "warning")
        selected_class = ""
    students = students_for_teacher(user)
    if selected_class:
        students = [student for student in students if student.student_profile and student.student_profile.class_name == selected_class]
    from app.services.teacher_export import build_class_overview_rows
    rows = build_class_overview_rows(students)
    return user, classes, selected_class, students, rows


def _teacher_attention(students):
    """導師首頁與名單共用：本班件數與預警（只算本機資料，缺曠只用學期合計，不送外部 AI）。"""
    from app.services import teacher_attention
    attention =teacher_attention.build(students)
    nudged = teacher_nudge.nudged_map([row["student"] for row in attention])
    for row in attention:  # 催辦：標出各原因最近是否已提醒（不動預警判定本身）
        row["nudged"] = nudged.get(row["student"].id, {})
        for flag in row["flags"]:
            flag["choices"] = teacher_nudge.TEMPLATES[flag["key"]]["choices"]
    return teacher_attention.review_counts(students), attention


def _today_summary(items):
    """工作台第一屏「今天有 N 件要你處理」（企劃書 A1）。items：[(件數, 分項文字, 連結)]，件數沿用首頁原有統計。
    0 件的不列。12-02 走查第 31 項：不再把第三種以後併成「其他 N 件」（主任 266 件裡 255 件是「其他」看不出是什麼），
    每一種都列一行、直接連到處理的地方；只放真正要這個人處理的事，「要留意的學生」不算待辦。"""
    items = [item for item in items if item[0]]
    total = sum(count for count, _text, _href in items)
    return {"total": total, "lines": [{"text": text, "href": href} for _count, text, href in items]}


# ┌ 工作台
# │ 這是什麼：使用者打開就會看到的頁面；導師工作台（2026-11-21 拆分）：只放「現在要處理什麼」——等你確認的備審、畢業門檻有缺口的學生，
# │ 網址：GET /teacher/dashboard
# │ 誰能用：導師（看上面的 @role_required）
# │ 畫面檔：app/templates/dashboard.html
# │ 讀寫的資料表：招生規則版本（AdmissionProgram）、缺曠學期合計（AttendanceSummary）、操作稽核紀錄（AuditLog）、導師班級關係（ClassAdvisor）、證照成果（CredentialRecord）、課程規劃版本（CurriculumVersion）、畢業門檻案件（GraduationCase）、課程與成績紀錄（LearningCourseRecord）、學習歷程產出（LearningProfileOutput）、通知（Notification）……
# │ 主要規則在：app/services/admin_guard.py 的 session_ok()、app/services/graduation_case_service.py 的 class_overview()、app/services/password_policy.py 的 fingerprint()、app/services/teacher_attention.py 的 build()、app/services/teacher_attention.py 的 review_counts()、app/services/teacher_export.py 的 build_class_overview_rows()……
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/dashboard.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 T-02 工作台｜程式
@main_bp.get("/teacher/dashboard")
@role_required("teacher")
def teacher_dashboard():
    """導師工作台（2026-11-21 拆分）：只放「現在要處理什麼」——等你確認的備審、畢業門檻有缺口的學生，
    下面是三個分頁的入口（畢業門檻、學生名單、目標校系）。完整內容各自一頁，和學生端一頁一件事一樣。
    「專題審查指派／我的審查」2026-10-10 定案不在本系統範圍，畫面拿掉；review 路由與舊資料保留。"""
    user, classes, selected_class, students, rows = _teacher_class_view()
    pending_rows = [row for row in rows if row["pending"]]
    if len(pending_rows) == 1:
        pending_href = url_for("teacher.student_detail", student_id=pending_rows[0]["student"].id)
    elif pending_rows:
        pending_href = url_for("main.teacher_roster", class_name=selected_class or None, pending=1)
    else:
        pending_href = None
    review_counts, attention = _teacher_attention(students)
    waiting = review_counts["pending"]
    from app.services import certificate_name_check
    name_waiting, name_student = certificate_name_check.awaiting_count(students)
    today = _today_summary([
        (waiting, f"{waiting} 份備審等你確認",
         pending_href or url_for("main.teacher_roster", status="pending", class_name=selected_class or None)),
        (name_waiting, f"{name_waiting} 份證照或成績單的姓名、學號和帳號不一致，等你看原圖確認",
         url_for("teacher.student_detail", student_id=name_student, _anchor="student-documents") if name_student else ""),
    ])
    # 12-02 第二輪驗收（第 31 項）：「需要關心的學生」不是待辦，原本被算進「今天有 N 件」（1 份備審＋3 位學生＝4 件）。
    # 仍列一行提醒，但不算進件數。
    if attention:
        today["lines"].append({"text": f"另外有 {len(attention)} 位學生需要關心（不算待辦）", "href": "#attention"})
    # 顯示畫面：app/templates/dashboard.html
    return render_template(
        "dashboard.html",
        today=today,
        title="教師工作台",
        user=user,
        classes=classes,
        selected_class=selected_class,
        class_rows=rows,
        review_counts=review_counts,
        attention=attention,
        target_statistics=_target_statistics(rows),
        pending_href=pending_href,
        grad=graduation_case_service.class_overview(students),
        grad_disclaimer=graduation_check_service.DISCLAIMER,
        category_keys=CATEGORY_KEYS,
        category_labels=CATEGORY_LABELS,
    )


# ┌ 畢業門檻
# │ 這是什麼：使用者打開就會看到的頁面；導師：本班畢業門檻提醒（人數、比例條、需要優先關心的學生）。
# │ 網址：GET /teacher/graduation
# │ 誰能用：導師（看上面的 @role_required）
# │ 畫面檔：app/templates/teacher_graduation.html
# │ 讀寫的資料表：招生規則版本（AdmissionProgram）、導師班級關係（ClassAdvisor）、證照成果（CredentialRecord）、課程規劃版本（CurriculumVersion）、畢業門檻案件（GraduationCase）、課程與成績紀錄（LearningCourseRecord）、學習歷程產出（LearningProfileOutput）、備審審查紀錄（PackageReview）、學習歷程成果（Portfolio）、原始文件（SourceDocument）……
# │ 主要規則在：app/services/admin_guard.py 的 session_ok()、app/services/graduation_case_service.py 的 class_overview()、app/services/password_policy.py 的 fingerprint()、app/services/teacher_export.py 的 build_class_overview_rows()、app/services/teacher_scope.py 的 advised_classes()、app/services/teacher_scope.py 的 students_for_teacher()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/teacher_graduation.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 T-03 畢業門檻｜程式
@main_bp.get("/teacher/graduation")
@role_required("teacher")
def teacher_graduation():
    """導師：本班畢業門檻提醒（人數、比例條、需要優先關心的學生）。"""
    user, classes, selected_class, students, rows = _teacher_class_view()
    # 顯示畫面：app/templates/teacher_graduation.html
    return render_template(
        "teacher_graduation.html",
        title="畢業門檻",
        user=user,
        classes=classes,
        selected_class=selected_class,
        grad=graduation_case_service.class_overview(students),
        grad_disclaimer=graduation_check_service.DISCLAIMER,
    )


# ┌ 學生名單
# │ 這是什麼：使用者打開就會看到的頁面；導師：本班學生名單（可搜尋、排序、只看待確認，匯出 Excel）。?pending=1 表示一進來就只看待確認。
# │ 網址：GET /teacher/roster
# │ 誰能用：導師（看上面的 @role_required）
# │ 畫面檔：app/templates/teacher_roster.html
# │ 讀寫的資料表：招生規則版本（AdmissionProgram）、缺曠學期合計（AttendanceSummary）、操作稽核紀錄（AuditLog）、導師班級關係（ClassAdvisor）、證照成果（CredentialRecord）、課程規劃版本（CurriculumVersion）、課程與成績紀錄（LearningCourseRecord）、學習歷程產出（LearningProfileOutput）、通知（Notification）、備審審查紀錄（PackageReview）……
# │ 主要規則在：app/services/admin_guard.py 的 session_ok()、app/services/password_policy.py 的 fingerprint()、app/services/teacher_attention.py 的 build()、app/services/teacher_attention.py 的 review_counts()、app/services/teacher_export.py 的 build_class_overview_rows()、app/services/teacher_nudge.py 的 nudged_map()……
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/teacher_roster.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 T-04 學生名單｜程式
@main_bp.get("/teacher/roster")
@role_required("teacher")
def teacher_roster():
    """導師：本班學生名單（可搜尋、排序、只看待確認，匯出 Excel）。?pending=1 表示一進來就只看待確認。"""
    user, classes, selected_class, students, rows = _teacher_class_view()
    review_counts, attention = _teacher_attention(students)
    # 顯示畫面：app/templates/teacher_roster.html
    return render_template(
        "teacher_roster.html",
        title="學生名單",
        user=user,
        classes=classes,
        selected_class=selected_class,
        class_rows=rows,
        review_counts=review_counts,
        attention_by_student={row["student"].id: row["flags"] for row in attention},
        only_pending=request.args.get("pending") == "1",
    )


# ┌ 目標校系
# │ 這是什麼：使用者打開就會看到的頁面；導師：本班目標學校統計（同一位學生選同一所學校的好幾個科系，學校只算一次）。
# │ 網址：GET /teacher/targets
# │ 誰能用：導師（看上面的 @role_required）
# │ 畫面檔：app/templates/teacher_targets.html
# │ 讀寫的資料表：招生規則版本（AdmissionProgram）、導師班級關係（ClassAdvisor）、證照成果（CredentialRecord）、課程規劃版本（CurriculumVersion）、課程與成績紀錄（LearningCourseRecord）、學習歷程產出（LearningProfileOutput）、備審審查紀錄（PackageReview）、學習歷程成果（Portfolio）、原始文件（SourceDocument）、學生基本資料（StudentProfile）……
# │ 主要規則在：app/services/admin_guard.py 的 session_ok()、app/services/password_policy.py 的 fingerprint()、app/services/teacher_export.py 的 build_class_overview_rows()、app/services/teacher_scope.py 的 advised_classes()、app/services/teacher_scope.py 的 students_for_teacher()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/teacher_targets.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 T-05 目標校系｜程式
@main_bp.get("/teacher/targets")
@role_required("teacher")
def teacher_targets():
    """導師：本班目標學校統計（同一位學生選同一所學校的好幾個科系，學校只算一次）。"""
    user, classes, selected_class, students, rows = _teacher_class_view()
    # 顯示畫面：app/templates/teacher_targets.html
    return render_template(
        "teacher_targets.html",
        title="目標校系",
        user=user,
        classes=classes,
        selected_class=selected_class,
        class_rows=rows,
        target_statistics=_target_statistics(rows),
    )


REVIEW_STATUS_TEXT = {"pending": "已送審，等你確認", "needs_revision": "你請學生修改", "confirmed": "你已確認"}


# ┌ 學生自傳
# │ 這是什麼：使用者打開就會看到的頁面；導師：本班每位學生、每個目標校系的自傳（第幾版、誰改的、送審狀態），點進去看全文或修改（2026-11-29）。
# │ 網址：GET /teacher/autobiographies
# │ 誰能用：導師（看上面的 @role_required）
# │ 畫面檔：app/templates/teacher_autobiographies.html
# │ 讀寫的資料表：招生規則版本（AdmissionProgram）、導師班級關係（ClassAdvisor）、證照成果（CredentialRecord）、課程規劃版本（CurriculumVersion）、課程與成績紀錄（LearningCourseRecord）、學習歷程產出（LearningProfileOutput）、備審審查紀錄（PackageReview）、學習歷程成果（Portfolio）、原始文件（SourceDocument）、學生基本資料（StudentProfile）……
# │ 主要規則在：app/services/admin_guard.py 的 session_ok()、app/services/autobiography_service.py 的 latest_draft()、app/services/autobiography_service.py 的 version_of()、app/services/package_service.py 的 latest_review()、app/services/password_policy.py 的 fingerprint()、app/services/teacher_export.py 的 build_class_overview_rows()……
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/teacher_autobiographies.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 T-06 學生自傳｜程式
@main_bp.get("/teacher/autobiographies")
@role_required("teacher")
def teacher_autobiographies():
    """導師：本班每位學生、每個目標校系的自傳（第幾版、誰改的、送審狀態），點進去看全文或修改（2026-11-29）。"""
    from app.services.autobiography_service import latest_draft, version_of
    user, classes, selected_class, students, rows = _teacher_class_view()
    items = []
    for row in rows:
        student = row["student"]
        entries = []
        for program in row["targets"]:
            draft = latest_draft(student, program)
            review = latest_review(student, program)
            content = (draft.content_json or {}) if draft else {}
            editor = content.get("editor_role") or ("student" if content.get("edited") else "ai")
            entries.append({
                "program": program,
                "draft": draft,
                "version": version_of(draft) if draft else None,
                "editor": {"teacher": "你修改過", "student": "學生已修改", "ai": "AI 草稿，學生還沒改"}.get(editor, ""),
                "review": REVIEW_STATUS_TEXT.get(review.status, "已送審") if review else "",
                "waiting": bool(review and review.status == "pending"),
            })
        items.append({"student": student, "entries": entries})
    counts = {
        "written": sum(1 for item in items if any(e["draft"] for e in item["entries"])),
        "waiting": sum(1 for item in items for e in item["entries"] if e["waiting"]),
    }
    # 顯示畫面：app/templates/teacher_autobiographies.html
    return render_template("teacher_autobiographies.html", title="學生自傳", user=user, classes=classes,
                           selected_class=selected_class, items=items, counts=counts)


# ┌ 實習履歷
# │ 這是什麼：使用者打開就會看到的頁面；導師：本班學生的實習履歷（專四起開放給導師看；顯示最後儲存時間），點進去看唯讀內容（2026-11-29）。
# │ 網址：GET /teacher/internship-resumes
# │ 誰能用：導師（看上面的 @role_required）
# │ 畫面檔：app/templates/teacher_internship_resumes.html
# │ 讀寫的資料表：招生規則版本（AdmissionProgram）、導師班級關係（ClassAdvisor）、證照成果（CredentialRecord）、課程規劃版本（CurriculumVersion）、課程與成績紀錄（LearningCourseRecord）、學習歷程產出（LearningProfileOutput）、備審審查紀錄（PackageReview）、學習歷程成果（Portfolio）、原始文件（SourceDocument）、學生基本資料（StudentProfile）……
# │ 主要規則在：app/services/admin_guard.py 的 session_ok()、app/services/internship_resume_draft.py 的 latest_row()、app/services/password_policy.py 的 fingerprint()、app/services/student_rules.py 的 internship_share_note()、app/services/teacher_export.py 的 build_class_overview_rows()、app/services/teacher_scope.py 的 advised_classes()……
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/teacher_internship_resumes.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 T-07 實習履歷｜程式
@main_bp.get("/teacher/internship-resumes")
@role_required("teacher")
def teacher_internship_resumes():
    """導師：本班學生的實習履歷（專四起開放給導師看；顯示最後儲存時間），點進去看唯讀內容（2026-11-29）。"""
    from app.services import internship_resume_draft as drafts
    user, classes, selected_class, students, rows = _teacher_class_view()
    items = []
    for row in rows:
        student = row["student"]
        note = student_rules.internship_share_note(student)
        saved = None if note else drafts.latest_row(student)
        items.append({"student": student, "note": note, "saved_at": saved.created_at if saved else None})
    # 顯示畫面：app/templates/teacher_internship_resumes.html
    return render_template("teacher_internship_resumes.html", title="實習履歷", user=user, classes=classes,
                           selected_class=selected_class, items=items,
                           saved_count=sum(1 for item in items if item["saved_at"]))


# ┌ 送出動作：處理頁面送出的資料（屬於「工作台」頁面上的按鈕或表單；函式名 teacher_class_summary）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /teacher/class-summary
# │ 誰能用：導師（看上面的 @role_required）
# │ 畫面檔：app/templates/teacher_class_summary.html
# │ 讀寫的資料表：導師班級關係（ClassAdvisor）、證照成果（CredentialRecord）、課程與成績紀錄（LearningCourseRecord）、學習歷程成果（Portfolio）、學生基本資料（StudentProfile）、系統設定（SystemSetting）、使用者帳號（User）、使用者身分組（UserIdentity）
# │ 主要規則在：app/services/admin_guard.py 的 session_ok()、app/services/password_policy.py 的 fingerprint()、app/services/teacher_ai_summary.py 的 summarize()、app/services/teacher_scope.py 的 advised_classes()、app/services/teacher_scope.py 的 students_for_teacher()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/teacher_class_summary.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 T-02 工作台｜程式（送出動作）
@main_bp.post("/teacher/class-summary")
@role_required("teacher")
def teacher_class_summary():
    from app.services.teacher_ai_summary import summarize
    user = get_current_user()
    selected = request.form.get("class_name", "").strip()
    if selected and selected not in advised_classes(user):
        # 12-28 大測試 T-14：和學生名單頁同一個做法——不是自己的班就改成全部負責班級並提示，不再回「沒有權限」
        from flask import flash
        flash("找不到這個班級（或不是您帶的班），已改成您帶的全部學生的摘要。", "warning")
        selected = ""
    students = students_for_teacher(user)
    if selected:
        students = [s for s in students if s.student_profile.class_name == selected]
    result = summarize(students)
    # 顯示畫面：app/templates/teacher_class_summary.html
    return render_template("teacher_class_summary.html", user=user, result=result, selected=selected)


def _target_progress(student, journey, targets):
    """導師工作台：每個目標校系的準備度與待補類別（組員 46531f2）。準備度不是錄取機率。"""
    from app.routes.teacher import gap_needs
    from app.services.gap_service import student_evidence
    if not targets:
        return []
    evidence = student_evidence(student, journey)
    rows = []
    for target in targets:
        gap = analyze_gap(student, target.program, journey, evidence)
        rows.append({
            "program": target.program,
            "readiness": gap["readiness"],
            "needs": gap_needs(gap),
            "pending_mapping": any(item["mapping_pending"] or item["fraction"] is None for item in gap["items"]),
        })
    return rows


def _target_statistics(rows):
    """本班選各學校、科系的人數：同一人選同校多個科系，學校只算一次（組員 46531f2）。
    選目標只代表有意願，不等於報名。"""
    schools = {}
    for row in rows:
        # 12-28 大測試 T-21：新舊學年度的系名寫法不同時看起來像兩個系，舊學年度的標出來
        old_ids = {item["program"].id for item in row.get("target_progress") or [] if item.get("old")}
        for program in row["targets"]:
            school = schools.setdefault(program.school_name, {"students": set(), "departments": {}})
            school["students"].add(row["student"].id)
            name = program.department_name + ("・舊學年度" if program.id in old_ids else "")
            school["departments"].setdefault(name, set()).add(row["student"].id)
    return sorted(
        ({"school": name, "count": len(data["students"]),
          "departments": [{"name": dept, "count": len(ids)}
                          for dept, ids in sorted(data["departments"].items(), key=lambda kv: (-len(kv[1]), kv[0]))]}
         for name, data in schools.items()),
        key=lambda item: (-item["count"], item["school"]),
    )


# ┌ 年級總覽
# │ 這是什麼：使用者打開就會看到的頁面；年級總覽（評審意見 5b）：科辦與管理員看專一到專五的統計，只算已確認資料。
# │ 網址：GET /grade-overview
# │ 誰能用：科辦教職員、系統管理員（看上面的 @role_required）
# │ 畫面檔：app/templates/grade_overview.html
# │ 讀寫的資料表：證照成果（CredentialRecord）、課程與成績紀錄（LearningCourseRecord）、學習歷程成果（Portfolio）、原始文件（SourceDocument）、學生基本資料（StudentProfile）、系統設定（SystemSetting）、使用者帳號（User）
# │ 主要規則在：app/services/admin_guard.py 的 session_ok()、app/services/assistant_permissions.py 的 require()、app/services/grade_overview.py 的 build()、app/services/password_policy.py 的 fingerprint()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/grade_overview.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 C-28 年級總覽｜程式
@main_bp.get("/grade-overview")
@role_required("staff", "admin")
def grade_overview():
    """年級總覽（評審意見 5b）：科辦與管理員看專一到專五的統計，只算已確認資料。"""
    from app.services import assistant_permissions, grade_overview as overview_service
    assistant_permissions.require(get_current_user(), "grade_overview")
    # 顯示畫面：app/templates/grade_overview.html
    return render_template("grade_overview.html", user=get_current_user(), overview=overview_service.build())


# 以科辦職稱決定可讀取的操作紀錄範圍。
# ┌ 操作紀錄
# │ 這是什麼：使用者打開就會看到的頁面；科辦操作紀錄（2026-11-13）：主任、副主任看科辦全部人的動作；科助與其他行政人員只看自己的。
# │ 網址：GET /staff/activity
# │ 誰能用：科辦教職員（看上面的 @role_required）
# │ 畫面檔：app/templates/staff_activity.html
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、系統設定（SystemSetting）、使用者帳號（User）
# │ 主要規則在：app/services/admin_guard.py 的 session_ok()、app/services/staff_roles.py 的 is_chief()、app/services/password_policy.py 的 fingerprint()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/staff_activity.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 F-16 操作紀錄｜程式
@main_bp.get("/staff/activity")
@role_required("staff")
def staff_activity():
    """科辦操作紀錄（2026-11-13）：主任、副主任看科辦全部人的動作；科助與其他行政人員只看自己的。
    只列動作與對象，不列內容；最近 200 筆，可依人篩選。"""
    from app.services import audit_service

    user = get_current_user()
    see_all = staff_roles.is_chief(user)
    staff = User.query.filter_by(role="staff").order_by(User.display_name).all() if see_all else [user]
    person = request.args.get("person", type=int)
    ids = [member.id for member in staff if not person or member.id == person]
    # 12-28 大測試 F-09：點色塊表、開學生資料每次都記一筆，核准、上架這些動作被洗到後面；加「不看查看類紀錄」
    kind = request.args.get("kind", "")
    if kind != "no_view":
        kind = ""
    query = AuditLog.query.filter(AuditLog.user_id.in_(ids))
    if kind == "no_view":
        query = query.filter(AuditLog.action.notin_(STAFF_VIEW_ACTIONS))
    logs = query.order_by(AuditLog.created_at.desc(), AuditLog.id.desc()).limit(200).all() if ids else []
    # 主任端走查 2026-11-26：「對象」原本顯示 user #1 這種資料庫編號，看不出是誰；改成學生姓名與學號
    user_ids = {log.target_id for log in logs if log.target_type == "user" and log.target_id}
    people = {}
    if user_ids:
        for member in User.query.filter(User.id.in_(user_ids)).all():
            profile = getattr(member, "student_profile", None)
            number = profile.student_no if profile and profile.student_no else member.username
            people[member.id] = f"{member.display_name}（{number}）"
    # 12-28 大測試 F-08：對象欄原本寫 form_item #2、announcement #2；把這 200 筆裡的表單、表單分類、公告各查一次名稱
    from app.models import Announcement, FormCategory, FormItem
    names = {}
    for kind_key, model, field, word in (("form_item", FormItem, "title", "表單"),
                                         ("form_category", FormCategory, "name", "表單分類"),
                                         ("announcement", Announcement, "title", "公告")):
        wanted = {log.target_id for log in logs if log.target_type == kind_key and log.target_id}
        if wanted:
            for row in model.query.filter(model.id.in_(wanted)).all():
                names[(kind_key, row.id)] = f"{word}：{getattr(row, field)}"
    # F-09：名單查看的紀錄把看的是哪一組寫在對象欄（組別只存在 detail 裡）
    for log in logs:
        if log.action == "staff.meeting_list":
            detail = log.detail_json if isinstance(log.detail_json, dict) else {}
            names[("log", log.id)] = detail.get("group") or "全部"
    # 顯示畫面：app/templates/staff_activity.html
    return render_template("staff_activity.html", user=user, logs=logs, staff=staff, person=person, kind=kind,
                           see_all=see_all, label=audit_service.label, people=people, names=names)


# 操作紀錄「不看查看類紀錄」要濾掉的動作（只是打開來看，沒有改任何資料）
STAFF_VIEW_ACTIONS = ("staff.meeting_list", "staff.student_view", "staff.student_document_view", "staff.work_view",
                      "staff.package_upload_view", "admission_result.view", "attendance.view")


# ┌ 工作台
# │ 這是什麼：使用者打開就會看到的頁面；顯示已啟用的待辦與科辦角色的常用入口。
# │ 網址：GET /staff/dashboard
# │ 誰能用：科辦教職員（看上面的 @role_required）
# │ 畫面檔：app/templates/dashboard.html
# │ 讀寫的資料表：招生規則版本（AdmissionProgram）、缺曠學期合計（AttendanceSummary）、證照成果（CredentialRecord）、課程規劃版本（CurriculumVersion）、表單項目（FormItem）、課程與成績紀錄（LearningCourseRecord）、學習歷程產出（LearningProfileOutput）、備審審查紀錄（PackageReview）、學校獎懲紀錄（SchoolAwardRecord）……
# │ 主要規則在：app/services/admin_guard.py 的 session_ok()、app/services/assistant_permissions.py 的 allowed()、app/services/chief_student_view.py 的 students()、app/services/form_source_agent.py 的 pending_items()、app/services/meeting_stats.py 的 build()……
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/dashboard.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 F-17 工作台｜程式
@main_bp.get("/staff/dashboard")
@role_required("staff")
def staff_dashboard():
    """顯示已啟用的待辦與科辦角色的常用入口。"""
    user = get_current_user()
    is_chief = staff_roles.is_chief(user)
    todos = _staff_todos(user, is_chief)
    attention = _chief_attention() if is_chief else []
    # 12-02 走查第 32 項：「有缺口／資料待確認的學生」是要留意的人數，不是今天要處理的件數，不加進總數（原本主任 266 件裡 255 件是這個）。
    today = _today_summary([(count, f"{count} 件{label}", href) for label, count, href, _hint in todos])
    # 顯示畫面：app/templates/dashboard.html
    return render_template(
        "dashboard.html",
        today=today,
        title="主任工作台" if is_chief else "科辦工作台",
        user=user,
        staff_is_chief=is_chief,
        staff_todos=todos,
        staff_attention=attention,
        data=_dashboard_meeting_chart(user),  # 12-01：工作台放和「達成率與預警」同一組統計圖（按年級）
        chart_more_url=url_for("staff.meeting_data"),
    )


_MEETING_CHART_CACHE = {}
MEETING_CHART_SECONDS = 120


def _dashboard_meeting_chart(user):
    """工作台的統計圖資料：和「達成率與預警」頁同一個算法，按年級分組。沒有那一頁權限的人回傳 None（不顯示）。
    12-02 走查第 36 項：原本這裡自己留 2 分鐘，和「達成率與預警」頁對不上（34 對 35）；
    改成兩頁共用 meeting_stats 裡同一份逐人資料（那裡留 2 分鐘），數字一定相同。"""
    from app.services import assistant_permissions, meeting_stats
    if not (staff_roles.is_chief(user) or (staff_roles.is_assistant(user) and assistant_permissions.allowed(user, "meeting_view"))):
        return None
    return meeting_stats.build(user, group_by="grade", grade=None, class_name="", cohort=None)


def _staff_todos(user, is_chief):
    """主任端走查 2026-11-26：工作台原本只把側欄再列一次，看不出今天要做什麼。
    改成列出「等這個人處理」的件數，每張卡直接連到處理的地方；0 件的不列。"""
    from app.models import TransferCreditRecord, TransferReviewCase
    from app.services import assistant_permissions, form_source_agent
    todos = []
    if is_chief:
        count = len(form_source_agent.pending_items())
        if count:
            todos.append(("表單待核准上架", count, url_for("forms.staff_forms") + "#pending", "核准後學生與老師才看得到"))
    if (is_chief or staff_roles.is_assistant(user)) and assistant_permissions.allowed(user, "transfer_review"):
        status = "chief_pending" if is_chief else "assistant_pending"
        count = TransferReviewCase.query.filter_by(status=status).count()
        if count:
            todos.append(("轉科案件待你" + ("確認" if is_chief else "核對"), count, url_for("staff.transfer_reviews"),
                          "管理員送來的轉科案件"))
    if assistant_permissions.allowed(user, "transfer_credit"):
        # 12-02 走查第 33 項：學生「尚未申請」的沒有資料可確認，不算待辦
        count = TransferCreditRecord.query.filter(TransferCreditRecord.teacher_confirmed.isnot(True),
                                                  TransferCreditRecord.status != "not_started").count()
        if count:
            todos.append(("轉學抵免待確認", count, url_for("staff.transfer_students", status="pending"),
                          "核對學生填的抵免進度"))
    return todos


def _chief_attention():
    """主任要留意的學生人數（不算待辦，只是提醒）：有缺口、資料待確認。"""
    import time
    from app.services import chief_student_view
    # 12-01：全科算一次要幾秒，和統計圖一樣留 2 分鐘（測試時不留）
    kept = _MEETING_CHART_CACHE.get("attention")
    if kept and time.monotonic() - kept[0] < MEETING_CHART_SECONDS and not current_app.testing:
        return kept[1]
    try:
        # 12-02 多人同時使用測試：這裡只要每位學生的畢業狀態，不用目標校系、自傳等細節欄位（全科補細節要多 1 秒多）
        rows = chief_student_view.summaries()
    except Exception:  # noqa: BLE001  統計失敗不要讓工作台打不開
        return []
    # 12-28 大測試 F-12：卡片人數和點進去的名單一樣不含延畢生，下面統計圖卻有算（28 對 34）；
    # 算法不動，在卡片小字寫出另有幾位延畢生沒算在裡面
    try:
        deferred = chief_student_view.summaries(class_name=chief_student_view.DEFERRED_FILTER)
    except Exception:  # noqa: BLE001
        deferred = []
    cards = []
    for key, hint in (("gap", "畢業門檻還有缺口"), ("check", "成績單或證照還沒確認，無法判斷")):
        extra = sum(1 for row in deferred if row["status_key"] == key)
        if extra:
            hint += f"（另有延畢生 {extra} 位沒有算在這裡，和名單一樣）"
        cards.append((chief_student_view.STATUS_FILTERS[key], sum(1 for row in rows if row["status_key"] == key),
                      url_for("staff.chief_students", status=key), hint))
    _MEETING_CHART_CACHE["attention"] = (time.monotonic(), cards)
    return cards


# ┌ 系統總覽
# │ 這是什麼：使用者打開就會看到的頁面；管理員首頁：上方是今天要處理的待辦（每張卡連到處理頁），下方是帳號人數與操作紀錄。
# │ 網址：GET /admin/dashboard
# │ 誰能用：系統管理員（看上面的 @role_required）
# │ 畫面檔：app/templates/admin_dashboard.html
# │ 讀寫的資料表：報考資格規則（AdmissionEligibilityRule）、招生規則版本（AdmissionProgram）、招生規則項目（AdmissionRequirementItem）、招生時程（AdmissionScheduleEvent）、AI 代理工作（AgentTask）、操作稽核紀錄（AuditLog）、導師班級關係（ClassAdvisor）、課程規劃版本（CurriculumVersion）、文件辨識結果（DocumentExtraction）、公開資料來源（PublicSource）……
# │ 主要規則在：app/services/admin_guard.py 的 session_ok()、app/services/admin_todos.py 的 admin_todos()、app/services/identities.py 的 teacher_ids_subquery()、app/services/journey_service.py 的 academic_year_of()、app/services/journey_service.py 的 current_grade()、app/services/password_policy.py 的 fingerprint()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/admin_dashboard.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 A-36 系統總覽｜程式
@main_bp.get("/admin/dashboard")
@role_required("admin")
def admin_dashboard():
    """管理員首頁：上方是今天要處理的待辦（每張卡連到處理頁），下方是帳號人數與操作紀錄。
    舊「全部送件／最近送件動態」2026-10-10 送審流程拿掉後不再顯示。"""
    from app.services.admin_todos import admin_todos
    user = db.session.get(User, session["user_id"])
    todos = admin_todos()
    # 顯示畫面：app/templates/admin_dashboard.html
    return render_template(
        "admin_dashboard.html",
        user=user,
        todos=todos,
        todo_total=sum(1 for todo in todos if todo["count"]),
        student_count=User.query.filter_by(role="student", is_active=True).count(),
        teacher_count=User.query.filter(User.id.in_(_teacher_ids()), User.is_active.is_(True)).count(),
        staff_count=User.query.filter_by(role="staff", is_active=True).count(),
        admin_chart=_admin_chart(),  # 12-01：管理員首頁的統計圖
    )


def _admin_chart():
    """管理員首頁統計圖的資料：帳號組成、各年級學生、近 14 天登入與上傳、沒有導師的班級數。只數筆數，不讀內容。"""
    from datetime import date, timedelta
    from app.models import ClassAdvisor, StudentProfile
    from app.services.journey_service import academic_year_of, current_grade
    active = User.query.filter(User.is_active.is_(True))
    roles = {"student": active.filter(User.role == "student").count(),
             "teacher": User.query.filter(User.id.in_(_teacher_ids()), User.is_active.is_(True)).count(),
             "staff": active.filter(User.role == "staff").count(),
             "admin": active.filter(User.role == "admin").count()}
    labels = {1: "專一", 2: "專二", 3: "專三", 4: "專四", 5: "專五"}
    grades = {label: 0 for label in labels.values()}
    deferred = 0
    profiles = (db.session.query(StudentProfile.admission_year, StudentProfile.deferred_graduation, StudentProfile.class_name)
                .join(User, User.id == StudentProfile.user_id).filter(User.is_active.is_(True), User.role == "student").all())
    for year, is_deferred, _class in profiles:
        if is_deferred:
            deferred += 1
            continue
        grade = current_grade(year)
        if grade in labels:
            grades[labels[grade]] += 1
    # 12-02 使用者：「有關延畢生的拿掉」——管理員統計圖不另列延畢生（延畢生也不算進各年級）
    # 近 14 天（台北時間）：每天登入次數與上傳檔案數
    today = (datetime.now(timezone.utc) + timedelta(hours=8)).date()
    first = today - timedelta(days=13)
    since = datetime.combine(first, datetime.min.time()) - timedelta(hours=8)
    def per_day(rows):
        counts = {}
        for (when,) in rows:
            day = (when + timedelta(hours=8)).date()
            counts[day] = counts.get(day, 0) + 1
        return counts
    # 12-28：學生登入記成 student.login、教職員記成 user.login，兩種都要算（原本只數教職員，學生登入不會讓這條線變高）
    logins = per_day(db.session.query(AuditLog.created_at).filter(AuditLog.action.in_(("student.login", "user.login")), AuditLog.created_at >= since).all())
    uploads = per_day(db.session.query(SourceDocument.created_at).filter(SourceDocument.created_at >= since).all())
    days = [{"label": f"{d.month}/{d.day}", "logins": logins.get(d, 0), "uploads": uploads.get(d, 0)}
            for d in (first + timedelta(days=i) for i in range(14))]
    year = academic_year_of(date.today())
    classes = {name for (_y, is_deferred, name) in profiles if name and not is_deferred}
    advised = {name for (name,) in db.session.query(ClassAdvisor.class_name).filter(ClassAdvisor.school_year == year).all()}
    # 12-28 大測試 A-13：上面寫的學生人數和五條年級長條加起來對不上（380 對 374），差的是不在專一到專五的學生；
    # 12-02 使用者說不另列延畢生的長條，所以不加長條，只在圖下寫一句有幾位沒畫在圖上
    return {"total": sum(roles.values()), "roles": roles, "grades": grades, "days": days,
            "grade_other": max(0, roles["student"] - sum(grades.values())),
            "login_total": sum(d["logins"] for d in days), "upload_total": sum(d["uploads"] for d in days),
            "login_week": sum(d["logins"] for d in days[7:]), "login_prev": sum(d["logins"] for d in days[:7]),
            "no_advisor": len(classes - advised)}


# ┌ 一般設定
# │ 這是什麼：使用者打開就會看到的頁面；系統設定（2026-11-26 從總覽搬出）：畢業門檻重新對照與教務處檢核日期、電子郵件通知、管理員登入網段。
# │ 網址：GET /admin/settings
# │ 誰能用：系統管理員（看上面的 @role_required）
# │ 畫面檔：app/templates/admin_settings.html
# │ 讀寫的資料表：系統設定（SystemSetting）、使用者帳號（User）
# │ 主要規則在：app/services/admin_guard.py 的 networks_text()、app/services/admin_guard.py 的 session_ok()、app/services/check_dates.py 的 dates()、app/services/email_notify.py 的 globally_enabled()、app/services/email_notify.py 的 smtp_ready()、app/services/password_policy.py 的 fingerprint()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/admin_settings.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 A-37 一般設定｜程式
@main_bp.get("/admin/settings")
@role_required("admin")
def admin_settings():
    """系統設定（2026-11-26 從總覽搬出）：畢業門檻重新對照與教務處檢核日期、電子郵件通知、管理員登入網段。"""
    # 12-28 大測試 A-18：存檔的提示改成只顯示一次（原本放在網址參數，重新整理還在，改網址也能塞字）
    from app.services import page_notice
    notice = page_notice.take("admin_settings")
    # 顯示畫面：app/templates/admin_settings.html
    return render_template(
        "admin_settings.html",
        user=db.session.get(User, session["user_id"]),
        check_dates=check_dates_service.dates(),
        email_notify_enabled=_email_notify_enabled(),
        email_smtp_ready=_email_smtp_ready(),
        check_dates_error=notice.get("check_dates_error"),
        login_networks=admin_guard.networks_text(),
        login_security_message=notice.get("login_security_message"),
        login_security_error=notice.get("login_security_error"),
        current_ip=request.remote_addr,
    )


# ┌ 管理員入口
# │ 這是什麼：跟著主功能走的附屬網址（下載、授權回來、進度查詢或看原檔）
# │ 網址：GET /admin
# │ 現場要改的話：
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 A-38 管理員入口｜程式
@main_bp.get("/admin")
def admin_legacy_route():
    # 處理完跳到「系統總覽」（A-36）
    return redirect(url_for("main.admin_dashboard"))


# ┌ 依身分進首頁
# │ 這是什麼：跟著主功能走的附屬網址（下載、授權回來、進度查詢或看原檔）
# │ 網址：GET /dashboard/<role>
# │ 誰能用：學生、導師、科辦教職員、系統管理員（看上面的 @role_required）
# │ 讀寫的資料表：系統設定（SystemSetting）、使用者帳號（User）
# │ 主要規則在：app/services/admin_guard.py 的 session_ok()、app/services/password_policy.py 的 fingerprint()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 C-29 依身分進首頁｜程式
@main_bp.get("/dashboard/<role>")
@role_required("student", "teacher", "staff", "admin")
def role_dashboard(role):
    user = db.session.get(User, session["user_id"])
    if role != user.role:
        # 沒有權限就擋下來，顯示「沒有權限」（403）
        abort(403)
    destinations = {
        "student": "main.student_dashboard",
        "teacher": "main.teacher_dashboard",
        "staff": "main.staff_dashboard",
        "admin": "main.admin_dashboard",
    }
    endpoint = destinations.get(role)
    if not endpoint:
        abort(403)
    return redirect(url_for(endpoint))


@main_bp.app_context_processor
def inject_e_certificate_switch():
    """雙重驗證等功能是否顯示入口（系統管理員「功能開關」頁控制；app/services/feature_switches.py）。
    電子獎狀 2026-12-27 整個拿掉，不再提供 show_e_certificate。"""
    from app.services import feature_switches
    return {"show_two_factor": feature_switches.is_enabled("two_factor"),
            # 12-02：修改密碼、忘記密碼收進功能開關（預設關；修改密碼管理員自己仍可用）
            "show_password_change": feature_switches.password_change_open(get_current_user()),
            "show_forgot_password": feature_switches.is_enabled("forgot_password"),
            # 「我的資料」總覽頁（11-27）：預設開啟；導覽列依此決定要不要放「總覽」與「獎狀」分頁
            "show_my_data_overview": feature_switches.is_enabled("my_data_overview"),
            # 系統效能（11-26）：管理員打開省效能模式時，base.html 在 <html> 加 data-perf-saver 與 data-perf="lite"
            "perf_saver": feature_switches.is_enabled("perf_saver"),
            # 12-28：帳號選單的「特效」三段設定要不要給大家選（預設不顯示，一律自動）
            "effects_menu": feature_switches.is_enabled("effects_menu"),
            # 新版版面（11-28）：學生改用左側欄；base.html、partials/nav.html 依此切換
            "new_layout": feature_switches.is_enabled("new_layout")}


@main_bp.app_context_processor
def inject_student_progress():
    """學生的每一頁都要顯示主線步驟列與「下一步」。"""
    user = get_current_user()
    if user and user.role == "student":
        from app.models.transfer_credit import TransferCreditRecord
        from app.services.student_progress import student_progress
        # 「抵免進度」只給轉學生：目前以「已建立抵免紀錄」判斷，其他學生從「我的五年」的小連結進入
        has_transfer = TransferCreditRecord.query.filter_by(student_id=user.id).first() is not None
        from app.services.assistant_agent_service import open_todo_count
        # 「我的待辦」放在學生主選單，旁邊顯示還沒完成幾項（11-04 使用者：原本藏在聊天視窗太不明顯）
        from app.services import milestones
        return {"student_progress": student_progress(user), "has_transfer_record": has_transfer,
                "autobiography_lock_note": student_rules.review_open_note(user),  # 自傳還沒開放時，導覽面板寫原因（蘋果規範 #31）
                "agent_todos": open_todo_count(user), "student_milestones": milestones.reached(user)}
    return {}


def _email_notify_enabled():
    from app.services import email_notify
    return email_notify.globally_enabled()


def _email_smtp_ready():
    from app.services import email_notify
    return email_notify.smtp_ready()


# ┌ 簡章截圖（管理員「一鍵更新」做出來的，放在 instance 資料夾，不在 static）
# │ 網址：GET /prospectus-image/<name>；誰能用：登入的人（簡章是學校公開資料，沒有個人資料）
# │ 主要規則在：app/services/prospectus_pages.py 的 image_path()
# 功能 S-45 目標校系、A-43 年度資料檢查｜程式
@main_bp.get("/prospectus-image/<name>")
@role_required("student", "teacher", "staff", "admin")
def prospectus_image(name):
    from app.services import prospectus_pages
    path = prospectus_pages.image_path(name)
    if path is None:
        abort(404)
    return send_file(path, mimetype="image/webp", max_age=3600)
