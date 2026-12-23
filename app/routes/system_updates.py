"""系統更新公告頁與管理員的發布頁（2026-12-24）。說明見 app/services/system_updates.py。"""

# 【這個檔案有哪些功能】報告時在 Antigravity 按 Ctrl+Shift+F 搜尋編號（例如 S-06）就能找到畫面、程式、資料表三層。
#   A-45 發布系統更新（/admin/updates）
#   C-40 系統更新（/updates）
# 每個函式上方都有「┌ … 現場要改的話」說明：先看那段，再照著改。
from flask import Blueprint, abort, flash, redirect, render_template, request, url_for

from app.extensions import db
from app.models import Announcement
from app.routes.main import get_current_user, role_required
from app.services import system_updates as service

system_updates_bp = Blueprint("system_updates", __name__)


# ┌ 系統更新
# │ 這是什麼：使用者打開就會看到的頁面；公告系統修好哪些功能、怎麼確認，有問題直接回報那一項
# │ 網址：GET /updates
# │ 誰能用：學生、導師、科辦教職員、系統管理員（看上面的 @role_required）
# │ 畫面檔：app/templates/system_updates.html
# │ 讀寫的資料表：公告（Announcement）
# │ 主要規則在：app/services/system_updates.py 的 published()、app/services/system_updates.py 的 view()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/system_updates.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 C-40 系統更新｜程式
@system_updates_bp.get("/updates")
@role_required("student", "teacher", "staff", "admin")
def page():
    role = request.args.get("role", "")
    role = role if role in service.ROLES else ""
    rows = service.published()
    counts = {key: sum(len(entry["items"]) for entry in service.view(rows, key)) for key in ("", *service.ROLES)}
    # 顯示畫面：app/templates/system_updates.html
    return render_template("system_updates.html", user=get_current_user(), updates=service.view(rows, role), role=role,
                           roles=service.ROLES, counts=counts)


# ┌ 發布系統更新
# │ 這是什麼：管理員寫一則系統更新、修改或下架以前的
# │ 網址：GET、POST /admin/updates；GET、POST /admin/updates/<int:update_id>
# │ 誰能用：系統管理員（看上面的 @role_required）
# │ 畫面檔：app/templates/admin_system_updates.html
# │ 讀寫的資料表：公告（Announcement）、操作稽核紀錄（AuditLog）、通知（Notification）、使用者帳號（User）
# │ 主要規則在：app/services/system_updates.py 的 read_form()、app/services/system_updates.py 的 publish()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/admin_system_updates.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・改每一項的欄位與字數上限 → 改上面「主要規則在」的 read_form()
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 A-45 發布系統更新｜程式
@system_updates_bp.route("/admin/updates", methods=["GET", "POST"])
@system_updates_bp.route("/admin/updates/<int:update_id>", methods=["GET", "POST"])
@role_required("admin")
def admin_page(update_id=None):
    user, row, error = get_current_user(), None, None
    if update_id is not None:
        row = db.session.get(Announcement, update_id)
        if row is None or row.kind != service.KIND or row.status != "published":
            # 找不到這筆資料，顯示「找不到」（404）
            abort(404)
    content = service.content_of(row) if row else {"note": "", "notify": service.last_notify(), "items": []}
    title = row.title if row else ""
    if request.method == "POST":
        try:
            title, content = service.read_form(request.form)
            if row:
                service.update(row, title, content, user)
                flash("已更新，沒有重複通知。", "success")
            else:
                row, people = service.publish(title, content, user)
                flash(f"已發布，通知了 {people} 人。", "success")
            # 處理完跳到「系統更新」（C-40）
            return redirect(url_for("system_updates.page") + f"#update-{row.id}")
        except service.UpdateError as exc:
            error, title = str(exc), request.form.get("title", "")
            content = {"note": request.form.get("note", ""), "notify": request.form.get("notify", "all"), "items": [
                {**{key: request.form.get(f"{key}-{n}", "") for key in ("what", "how", "page", "ref")},
                 "roles": request.form.getlist(f"roles-{n}")}
                for n in range(service.MAX_ITEMS) if any(request.form.get(f"{key}-{n}", "").strip() for key in ("what", "how", "page", "ref"))]}
    # 顯示畫面：app/templates/admin_system_updates.html
    return render_template("admin_system_updates.html", user=user, row=row, title=title, content=content, error=error,
                           roles=service.ROLES, notify_choices=service.NOTIFY, rows=service.all_rows(), max_items=service.MAX_ITEMS,
                           item_count=lambda r: len(service.content_of(r)["items"])), (400 if error else 200)


# ┌ 送出動作：下架一則系統更新（屬於「發布系統更新」頁面上的按鈕；函式名 withdraw）
# │ 網址：POST /admin/updates/<int:update_id>/withdraw
# │ 誰能用：系統管理員（看上面的 @role_required）
# │ 讀寫的資料表：公告（Announcement）、操作稽核紀錄（AuditLog）、通知（Notification）
# │ 主要規則在：app/services/system_updates.py 的 withdraw()
# 功能 A-45 發布系統更新｜程式（送出動作）
@system_updates_bp.post("/admin/updates/<int:update_id>/withdraw")
@role_required("admin")
def withdraw(update_id):
    row = db.session.get(Announcement, update_id)
    if row is None or row.kind != service.KIND:
        # 找不到這筆資料，顯示「找不到」（404）
        abort(404)
    try:
        service.withdraw(row, get_current_user())
        flash("已下架，大家看不到這則了；紀錄還在。", "success")
    except service.UpdateError as exc:
        flash(str(exc), "warning")
    return redirect(url_for("system_updates.admin_page"))
