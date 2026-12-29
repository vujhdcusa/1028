"""管理員：登入紀錄（成功／失敗篩選、單筆詳情）與系統安全自我檢查（2026-11-25）。

登入紀錄讀 audit_logs，只顯示白名單欄位（帳號文字、網路位址），不傾印 detail_json 全部內容。
安全自我檢查只顯示狀態，不顯示任何金鑰或密碼（見 app/services/security_check.py）。
"""

# 【這個檔案有哪些功能】報告時在 Antigravity 按 Ctrl+Shift+F 搜尋編號（例如 S-06）就能找到畫面、程式、資料表三層。
#   A-28 登入紀錄（/admin/login-logs）
#   A-29 登入紀錄明細（/admin/login-logs/<int:log_id>）
#   A-30 資安檢查（/admin/security-check）
# 每個函式上方都有「┌ … 現場要改的話」說明：先看那段，再照著改。
from flask import Blueprint, abort, current_app, render_template, request, url_for

from app.extensions import db
from app.models import AuditLog, User
from app.routes.main import get_current_user, role_required
from app.services import audit_service, security_check

admin_security_bp = Blueprint("admin_security", __name__)

SUCCESS_ACTIONS = ("student.login", "user.login")
FAILED_ACTIONS = ("student.login_failed", "staff.login_failed", "admin.login_failed", "login.failed", "two_factor.failed", "account.locked",
                  # 12-28 大測試 A-07：在伺服器本機打錯管理員密碼另記這個動作（不算鎖定次數），以前登入紀錄篩不到
                  "admin.login_failed_local")
LOGIN_ACTIONS = SUCCESS_ACTIONS + FAILED_ACTIONS
PAGE_SIZE = 20
ROLE_LABELS = {"student": "學生", "teacher": "導師", "staff": "科辦", "admin": "管理員"}


def _page(value):
    try:
        return max(1, int(value))
    except (TypeError, ValueError):
        return 1


def _attempted_name(log):
    """失敗紀錄裡使用者輸入的帳號文字（只取 username 一個欄位）；成功紀錄用登入者的帳號。"""
    if log.user is not None:
        return log.user.username
    name = (log.detail_json or {}).get("username") if isinstance(log.detail_json, dict) else None
    return str(name)[:80] if name else ""


# ┌ 登入紀錄
# │ 這是什麼：使用者打開就會看到的頁面
# │ 網址：GET /admin/login-logs
# │ 誰能用：系統管理員（看上面的 @role_required）
# │ 畫面檔：app/templates/admin_login_logs.html
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、使用者帳號（User）
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/admin_login_logs.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 A-28 登入紀錄｜程式
@admin_security_bp.get("/admin/login-logs")
@role_required("admin")
def login_logs():
    result = request.args.get("result", "")
    if result not in ("success", "failed"):
        result = ""
    q = request.args.get("q", "").strip()[:50]
    base = AuditLog.query.filter(AuditLog.action.in_(LOGIN_ACTIONS))
    if q:
        like = f"%{q}%"
        matched = [u.id for u in User.query.filter(User.username.ilike(like)).all()]
        # 失敗紀錄沒有使用者編號，帳號文字在 detail_json；資料量小，取近 500 筆比對
        recent = base.order_by(AuditLog.id.desc()).limit(500).all()
        ids = [r.id for r in recent if r.user_id in matched or q.lower() in _attempted_name(r).lower()]
        base = base.filter(AuditLog.id.in_(ids or [0]))
    # 12-02 篩選連動：成功／失敗的件數依搜尋的帳號計算（原本不管搜尋，件數和點進去的筆數對不起來）
    counts = {
        "": base.count(),
        "success": base.filter(AuditLog.action.in_(SUCCESS_ACTIONS)).count(),
        "failed": base.filter(AuditLog.action.in_(FAILED_ACTIONS)).count(),
    }
    query = base
    if result == "success":
        query = query.filter(AuditLog.action.in_(SUCCESS_ACTIONS))
    elif result == "failed":
        query = query.filter(AuditLog.action.in_(FAILED_ACTIONS))
    total = query.count()
    pages = max(1, -(-total // PAGE_SIZE))
    page = min(_page(request.args.get("page")), pages)
    logs = (query.order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
            .offset((page - 1) * PAGE_SIZE).limit(PAGE_SIZE).all())
    # 顯示畫面：app/templates/admin_login_logs.html
    return render_template("admin_login_logs.html", user=get_current_user(), logs=logs, result=result, q=q,
                           counts=counts, page=page, pages=pages, total=total, success_actions=SUCCESS_ACTIONS,
                           attempted=_attempted_name, label=audit_service.label, role_labels=ROLE_LABELS)


# ┌ 登入紀錄明細
# │ 這是什麼：使用者打開就會看到的頁面
# │ 網址：GET /admin/login-logs/<int:log_id>
# │ 誰能用：系統管理員（看上面的 @role_required）
# │ 畫面檔：app/templates/admin_login_log_detail.html
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/admin_login_log_detail.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 A-29 登入紀錄明細｜程式
@admin_security_bp.get("/admin/login-logs/<int:log_id>")
@role_required("admin")
def login_log_detail(log_id):
    log = db.session.get(AuditLog, log_id)
    if log is None or log.action not in LOGIN_ACTIONS:
        # 找不到這筆資料，顯示「找不到」（404）
        abort(404)
    # 顯示畫面：app/templates/admin_login_log_detail.html
    return render_template("admin_login_log_detail.html", user=get_current_user(), log=log,
                           success=log.action in SUCCESS_ACTIONS, attempted=_attempted_name(log),
                           label=audit_service.label, role_labels=ROLE_LABELS)


# ┌ 資安檢查
# │ 這是什麼：使用者打開就會看到的頁面
# │ 網址：GET /admin/security-check
# │ 誰能用：系統管理員（看上面的 @role_required）
# │ 畫面檔：app/templates/admin_security_check.html
# │ 讀寫的資料表：系統設定（SystemSetting）、使用者帳號（User）
# │ 主要規則在：app/services/security_check.py 的 protections()、app/services/security_check.py 的 run()、app/services/security_check.py 的 summary()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/admin_security_check.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 A-30 資安檢查｜程式
@admin_security_bp.get("/admin/security-check")
@role_required("admin")
def security_check_page():
    items = security_check.run()
    # 顯示畫面：app/templates/admin_security_check.html
    return render_template("admin_security_check.html", user=get_current_user(), items=items,
                           counts=security_check.summary(items), protections=security_check.protections(current_app.config["MAX_CONTENT_LENGTH"] // 1048576),
                           audit=security_check.LAST_AUDIT)
