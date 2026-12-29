"""身分組（2026-11-28）：管理員給或拿掉身分組；老師、科辦本人在身分組之間切換目前身分。"""

# 【這個檔案有哪些功能】報告時在 Antigravity 按 Ctrl+Shift+F 搜尋編號（例如 S-06）就能找到畫面、程式、資料表三層。
#   C-19 公開首頁（/）
# 每個函式上方都有「┌ … 現場要改的話」說明：先看那段，再照著改。
from flask import Blueprint, abort, flash, redirect, request, url_for

from app.extensions import db
from app.models import User
from app.routes.main import get_current_user, role_required
from app.services import identities

identity_bp = Blueprint("identity", __name__)

DASHBOARDS = {"teacher": "main.teacher_dashboard", "staff": "main.staff_dashboard"}


@identity_bp.app_context_processor
def inject_identity_choices():
    def identity_choices(user):
        """帳號選單用：有兩個以上身分組才回傳 [(role, 標籤, 是否目前身分)]。"""
        if not user or user.role not in identities.GRANTABLE:
            return []
        items = identities.available(user)
        if len(items) < 2:
            return []
        return [(role, identities.label(role, title), role == user.role) for role, title in items]

    def local_admin_quick():
        """伺服器電腦上直接開的展示站：管理員快速登入（公開網址一律沒有）。"""
        from flask import current_app
        from app.services import two_factor
        password = current_app.config.get("DEMO_ADMIN_QUICK_PASSWORD")
        if not password or current_app.config.get("FLASK_ENV") == "production" or not two_factor.direct_local_request():
            return None
        return {"role": "admin", "label": "管理員", "username": "admin", "password": password,
                "name": "管理員", "note": "只在本機顯示"}

    return {"identity_choices": identity_choices, "identity_rows": identities.available,
            "identity_label": identities.label, "local_admin_quick": local_admin_quick}


def _account(user_id):
    from app.services import staff_accounts
    account = db.session.get(User, user_id) or abort(404)
    staff_accounts.require_can_manage(get_current_user(), account)
    return account


def _back(account):
    return redirect(url_for("admin.accounts", uid=account.id) + f"#account-{account.id}")


# ┌ 送出動作：處理頁面送出的資料（屬於「公開首頁」頁面上的按鈕或表單；函式名 grant）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /admin/accounts/<int:user_id>/identities
# │ 誰能用：系統管理員（看上面的 @role_required）
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、使用者帳號（User）、使用者身分組（UserIdentity）
# │ 主要規則在：app/services/identities.py 的 grant()、app/services/staff_accounts.py 的 require_can_manage()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 C-19 公開首頁｜程式（送出動作）
@identity_bp.post("/admin/accounts/<int:user_id>/identities")
@role_required("admin")
def grant(user_id):
    account = _account(user_id)
    try:
        identities.grant(get_current_user(), account, request.form.get("role", ""),
                         request.form.get("job_title"), request.form.get("job_title_other", ""))
    except ValueError as error:
        db.session.rollback()
        # 送來的資料格式不對，顯示錯誤（400）
        abort(400, description=str(error))
    # 到這一行才真的存進資料庫（前面都只是準備）
    db.session.commit()
    # 畫面上方跳出的提示訊息：要改字就改引號裡的中文
    flash(f"已幫 {account.display_name} 加上身分，對方可以從帳號選單切換。")  # 12-01 走查
    return _back(account)


# ┌ 送出動作：按下「撤銷」類按鈕後的處理（屬於「公開首頁」頁面上的按鈕或表單；函式名 revoke）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /admin/accounts/<int:user_id>/identities/<role>/remove
# │ 誰能用：系統管理員（看上面的 @role_required）
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、使用者帳號（User）、使用者身分組（UserIdentity）
# │ 主要規則在：app/services/identities.py 的 revoke()、app/services/staff_accounts.py 的 require_can_manage()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 C-19 公開首頁｜程式（送出動作）
@identity_bp.post("/admin/accounts/<int:user_id>/identities/<role>/remove")
@role_required("admin")
def revoke(user_id, role):
    account = _account(user_id)
    try:
        identities.revoke(get_current_user(), account, role)
    except ValueError as error:
        db.session.rollback()
        # 送來的資料格式不對，顯示錯誤（400）
        abort(400, description=str(error))
    # 到這一行才真的存進資料庫（前面都只是準備）
    db.session.commit()
    return _back(account)


# ┌ 送出動作：處理頁面送出的資料（屬於「公開首頁」頁面上的按鈕或表單；函式名 switch）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /account/identity
# │ 誰能用：導師、科辦教職員（看上面的 @role_required）
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、使用者身分組（UserIdentity）
# │ 主要規則在：app/services/identities.py 的 switch()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 C-19 公開首頁｜程式（送出動作）
@identity_bp.post("/account/identity")
@role_required("teacher", "staff")
def switch():
    user = get_current_user()
    role = request.form.get("role", "")
    try:
        identities.switch(user, role)
    except ValueError:
        db.session.rollback()
        # 沒有權限就擋下來，顯示「沒有權限」（403）
        abort(403)
    # 到這一行才真的存進資料庫（前面都只是準備）
    db.session.commit()
    return redirect(url_for(DASHBOARDS[user.role]))
