"""表單下載區（UC-28／F-53）：學生與老師 /forms 下載；科辦 /staff/forms 管理分類、上架、改版、下架。

規則都在 services/form_library_service.py；收件功能 2026-10-09 暫停，這裡沒有。
"""

# 【這個檔案有哪些功能】報告時在 Antigravity 按 Ctrl+Shift+F 搜尋編號（例如 S-06）就能找到畫面、程式、資料表三層。
#   C-13 表單下載（/forms）
#   C-14 下載表單（/forms/<int:item_id>/download）
#   F-11 檢查表單連結（/staff/forms/links）
#   F-12 表單管理（/staff/forms）
#   F-13 表單明細與版本（/staff/forms/<int:item_id>）
#   F-14 下載表單某一版（/staff/forms/versions/<int:version_id>/download）
# 每個函式上方都有「┌ … 現場要改的話」說明：先看那段，再照著改。
from datetime import datetime, timezone

from flask import Blueprint, abort, flash, redirect, render_template, request, send_file, session, url_for

from app.extensions import db
from app.models import FormCategory, FormItem, FormItemVersion
from app.routes.main import get_current_user, role_required
from app.services import assistant_permissions, audit_service, storage_service
from app.services import form_library_service as service
from app.services import form_source_agent as agent
from app.services.school_form_links import school_form_links
from app.services.certificate_service import can_approve

forms_bp = Blueprint("forms", __name__)


def _send(version):
    path = storage_service.local_path_or_none(version.file_path)
    if path is None:
        abort(404)
    response = send_file(path.resolve(), as_attachment=True, download_name=version.original_filename)
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


def _item_or_404(item_id):
    item = db.session.get(FormItem, item_id)
    if not item:
        abort(404)
    return item


# ---------- 學生與老師 ----------

# ┌ 表單下載
# │ 這是什麼：使用者打開就會看到的頁面
# │ 網址：GET /forms
# │ 誰能用：學生、導師、科辦教職員、系統管理員（看上面的 @role_required）
# │ 畫面檔：app/templates/forms_list.html
# │ 讀寫的資料表：表單分類（FormCategory）
# │ 主要規則在：app/services/form_library_service.py 的 visible_items()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/forms_list.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 C-13 表單下載｜程式
@forms_bp.get("/forms")
@role_required("student", "teacher", "staff", "admin")
def form_list():
    user = get_current_user()
    q = request.args.get("q", "").strip()
    school_links = [
        (group, [(label, url) for label, url in links if q in label or q in group])
        for group, links in school_form_links()
    ]
    # 顯示畫面：app/templates/forms_list.html
    return render_template("forms_list.html", user=user, groups=service.visible_items(user, q), q=q,
                           school_links=[(group, links) for group, links in school_links if links],
                           extension=lambda name: name.rsplit(".", 1)[-1].upper() if "." in name else "")


# ┌ 下載表單
# │ 這是什麼：跟著主功能走的附屬網址（下載、授權回來、進度查詢或看原檔）
# │ 網址：GET /forms/<int:item_id>/download
# │ 誰能用：學生、導師、科辦教職員、系統管理員（看上面的 @role_required）
# │ 讀寫的資料表：表單項目（FormItem）、使用者帳號（User）
# │ 主要規則在：app/services/form_library_service.py 的 can_download()、app/services/storage_service.py 的 local_path_or_none()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 C-14 下載表單｜程式
@forms_bp.get("/forms/<int:item_id>/download")
@role_required("student", "teacher", "staff", "admin")
def form_download(item_id):
    item = _item_or_404(item_id)
    if not service.can_download(get_current_user(), item):
        # 沒有權限就擋下來，顯示「沒有權限」（403）
        abort(403)
    if not item.latest_version:
        # 找不到這筆資料，顯示「找不到」（404）
        abort(404)
    return _send(item.latest_version)


# ---------- 科辦 ----------

def _audience(form):
    return bool(form.get("open_to_students")), bool(form.get("open_to_teachers"))


def _category_from(form):
    try:
        category = db.session.get(FormCategory, int(form.get("category_id", "")))
    except ValueError:
        category = None
    return category


def _render_manage(error=None, status=200, form=None, sync_result=None):
    categories = FormCategory.query.order_by(FormCategory.sort_order, FormCategory.name).all()
    user = get_current_user()
    return render_template("staff_forms.html", user=user, categories=categories,
                           error=error, form=form or {}, broken_links=service.broken_link_count(),
                           link_labels=service.LINK_STATUS_LABELS, can_approve=can_approve(user),
                           pending=agent.pending_items(), sources=agent.current_sources(), sync_result=sync_result), status


# ---------- 學校網站連結檢查（科辦與管理員） ----------

# ┌ 檢查表單連結
# │ 這是什麼：使用者打開就會看到的頁面
# │ 網址：GET /staff/forms/links
# │ 誰能用：科辦教職員、系統管理員（看上面的 @role_required）
# │ 畫面檔：app/templates/staff_form_links.html
# │ 讀寫的資料表：表單項目（FormItem）、系統設定（SystemSetting）
# │ 主要規則在：app/services/assistant_permissions.py 的 require()、app/services/form_library_service.py 的 linked_items()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/staff_form_links.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 F-11 檢查表單連結｜程式
@forms_bp.get("/staff/forms/links")
@role_required("staff", "admin")
def staff_links():
    assistant_permissions.require(get_current_user(), "form_sync")
    items = service.linked_items()
    # 顯示畫面：app/templates/staff_form_links.html
    return render_template("staff_form_links.html", user=get_current_user(), items=items,
                           link_labels=service.LINK_STATUS_LABELS, timeout=service.LINK_TIMEOUT_SECONDS,
                           broken=[item for item in items if item.link_status == "broken"])


# ┌ 送出動作：處理頁面送出的資料（屬於「檢查表單連結」頁面上的按鈕或表單；函式名 staff_links_check）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /staff/forms/links/check
# │ 誰能用：科辦教職員、系統管理員（看上面的 @role_required）
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、表單項目（FormItem）、系統設定（SystemSetting）
# │ 主要規則在：app/services/assistant_permissions.py 的 require()、app/services/audit_service.py 的 record()、app/services/form_library_service.py 的 check_all_links()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 F-11 檢查表單連結｜程式（送出動作）
@forms_bp.post("/staff/forms/links/check")
@role_required("staff", "admin")
def staff_links_check():
    assistant_permissions.require(get_current_user(), "form_sync")
    """按「檢查連結」才連線；每個連結有逾時，只記狀態碼。"""
    summary = service.check_all_links()
    audit_service.record(get_current_user(), "form.check_links", detail=summary)
    # 到這一行才真的存進資料庫（前面都只是準備）
    db.session.commit()
    # 處理完跳到「檢查表單連結」（F-11）
    return redirect(url_for("forms.staff_links"))


# ┌ 表單管理
# │ 這是什麼：使用者打開就會看到的頁面
# │ 網址：GET /staff/forms
# │ 誰能用：科辦教職員（看上面的 @role_required）
# │ 畫面檔：app/templates/staff_forms.html
# │ 讀寫的資料表：表單分類（FormCategory）、表單項目（FormItem）
# │ 主要規則在：app/services/certificate_service.py 的 can_approve()、app/services/form_library_service.py 的 broken_link_count()、app/services/form_source_agent.py 的 pending_items()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/staff_forms.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 F-12 表單管理｜程式
@forms_bp.get("/staff/forms")
@role_required("staff")
def staff_forms():
    return _render_manage(sync_result=session.pop("form_sync_result", None))


# 從設定的來源同步表單；是否可發布另走既有權限與審查流程。
# ┌ 送出動作：按下「同步」類按鈕後的處理（屬於「檢查表單連結」頁面上的按鈕或表單；函式名 staff_sync）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /staff/forms/sync
# │ 誰能用：科辦教職員（看上面的 @role_required）
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、表單分類（FormCategory）、表單項目（FormItem）、表單檔案版本（FormItemVersion）、系統設定（SystemSetting）、使用者帳號（User）
# │ 主要規則在：app/services/assistant_permissions.py 的 require()、app/services/audit_service.py 的 record()、app/services/form_source_agent.py 的 sync()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 F-11 檢查表單連結｜程式（送出動作）
@forms_bp.post("/staff/forms/sync")
@role_required("staff")
def staff_sync():
    assistant_permissions.require(get_current_user(), "form_sync")
    """代理到學校官網、資管科官網抓表單（2026-11-13）：新表單待核准，已核准的有新檔就加一版。"""
    user = get_current_user()
    result = agent.sync(user)
    audit_service.record(user, "form.agent_sync", detail={"new": len(result["new"]), "updated": len(result["updated"]),
                                                           "errors": len(result["errors"])})
    # 到這一行才真的存進資料庫（前面都只是準備）
    db.session.commit()
    # 11-27 走查：結果暫存後跳回管理頁（只顯示一次），重新整理不會再送出一次「更新表單」
    session["form_sync_result"] = {"new": list(result.get("new", []))[:200], "updated": list(result.get("updated", []))[:200],
                                   "unchanged": int(result.get("unchanged", 0)), "errors": list(result.get("errors", []))[:200]}
    # 處理完跳到「表單管理」（F-12）
    return redirect(url_for("forms.staff_forms"))


def _approve_or_403(item):
    user = get_current_user()
    if not can_approve(user):
        abort(403)
    agent.approve(item, user)
    audit_service.record(user, "form.approve", "form_item", item.id)


# ┌ 送出動作：按下「核准」類按鈕後的處理（屬於「表單明細與版本」頁面上的按鈕或表單；函式名 staff_approve）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /staff/forms/<int:item_id>/approve
# │ 誰能用：科辦教職員（看上面的 @role_required）
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、表單項目（FormItem）
# │ 主要規則在：app/services/audit_service.py 的 record()、app/services/certificate_service.py 的 can_approve()、app/services/form_source_agent.py 的 approve()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 F-13 表單明細與版本｜程式（送出動作）
@forms_bp.post("/staff/forms/<int:item_id>/approve")
@role_required("staff")
def staff_approve(item_id):
    item = _item_or_404(item_id)
    _approve_or_403(item)
    # 到這一行才真的存進資料庫（前面都只是準備）
    db.session.commit()
    # 畫面上方跳出的提示訊息：要改字就改引號裡的中文
    flash(f"「{item.title}」已核准上架。")
    return redirect(url_for("forms.staff_forms") + "#pending")


# ┌ 送出動作：按下「核准」類按鈕後的處理（屬於「檢查表單連結」頁面上的按鈕或表單；函式名 staff_approve_all）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /staff/forms/approve-all
# │ 誰能用：科辦教職員（看上面的 @role_required）
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、表單項目（FormItem）
# │ 主要規則在：app/services/audit_service.py 的 record()、app/services/certificate_service.py 的 can_approve()、app/services/form_source_agent.py 的 approve()、app/services/form_source_agent.py 的 pending_items()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 F-11 檢查表單連結｜程式（送出動作）
@forms_bp.post("/staff/forms/approve-all")
@role_required("staff")
def staff_approve_all():
    if not can_approve(get_current_user()):
        # 沒有權限就擋下來，顯示「沒有權限」（403）
        abort(403)
    items = agent.pending_items()
    for item in items:
        _approve_or_403(item)
    # 到這一行才真的存進資料庫（前面都只是準備）
    db.session.commit()
    # 畫面上方跳出的提示訊息：要改字就改引號裡的中文
    flash(f"已核准上架 {len(items)} 份表單。")
    return redirect(url_for("forms.staff_forms") + "#pending")


# ┌ 送出動作：按下「發布」類按鈕後的處理（屬於「檢查表單連結」頁面上的按鈕或表單；函式名 staff_publish）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /staff/forms
# │ 誰能用：科辦教職員（看上面的 @role_required）
# │ 畫面檔：app/templates/staff_forms.html
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、表單分類（FormCategory）、表單項目（FormItem）、表單檔案版本（FormItemVersion）、系統設定（SystemSetting）、使用者帳號（User）
# │ 主要規則在：app/services/assistant_permissions.py 的 require()、app/services/audit_service.py 的 record()、app/services/certificate_service.py 的 can_approve()、app/services/form_library_service.py 的 add_version()、app/services/form_library_service.py 的 broken_link_count()、app/services/form_library_service.py 的 clean_url()……
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/staff_forms.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 F-11 檢查表單連結｜程式（送出動作）
@forms_bp.post("/staff/forms")
@role_required("staff")
def staff_publish():
    assistant_permissions.require(get_current_user(), "form_manage")
    user = get_current_user()
    form = request.form
    category = _category_from(form)
    title = form.get("title", "").strip()
    students, teachers = _audience(form)
    uploaded = request.files.get("file")
    if not category:
        return _render_manage("請選擇分類；還沒有分類時先在下方新增。", 400, form)
    if not title:
        return _render_manage("請填表單名稱。", 400, form)
    too_long = _too_long(form)
    if too_long:
        return _render_manage(too_long, 400, form)
    if not (students or teachers):
        return _render_manage("請至少勾選一個開放對象（學生或老師）。", 400, form)
    has_file = bool(uploaded and uploaded.filename)
    try:
        source_url = service.clean_url(form.get("source_url"))
    except service.LinkRejected as error:
        return _render_manage(str(error), 400, form)
    if not has_file and not source_url:
        return _render_manage("請選擇要上架的檔案，或填學校網站連結（至少要有一個）。", 400, form)
    approver = can_approve(user)  # 科助手動上架的也要等主任、副主任核准
    item = FormItem(category=category, title=title, description=form.get("description", "").strip() or None,
                    open_to_students=students, open_to_teachers=teachers, is_published=approver,
                    created_by_id=user.id, source_url=source_url, origin="manual",
                    approved_by_id=user.id if approver else None,
                    approved_at=datetime.now(timezone.utc) if approver else None)
    db.session.add(item)
    db.session.flush()
    try:
        if has_file:
            service.add_version(item, uploaded.filename, uploaded.read(), user)
    except service.UploadRejected as error:
        db.session.rollback()
        return _render_manage(str(error), 400, form)
    audit_service.record(user, "form.publish", "form_item", item.id)
    # 到這一行才真的存進資料庫（前面都只是準備）
    db.session.commit()
    # 處理完跳到「表單明細與版本」（F-13）
    return redirect(url_for("forms.staff_detail", item_id=item.id))


# ┌ 送出動作：按下「新增」類按鈕後的處理（屬於「檢查表單連結」頁面上的按鈕或表單；函式名 staff_category_create）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /staff/forms/categories
# │ 誰能用：科辦教職員（看上面的 @role_required）
# │ 畫面檔：app/templates/staff_forms.html
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、表單分類（FormCategory）、表單項目（FormItem）、系統設定（SystemSetting）
# │ 主要規則在：app/services/assistant_permissions.py 的 require()、app/services/audit_service.py 的 record()、app/services/certificate_service.py 的 can_approve()、app/services/form_library_service.py 的 broken_link_count()、app/services/form_source_agent.py 的 pending_items()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/staff_forms.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 F-11 檢查表單連結｜程式（送出動作）
@forms_bp.post("/staff/forms/categories")
@role_required("staff")
def staff_category_create():
    assistant_permissions.require(get_current_user(), "form_category")
    name = request.form.get("name", "").strip()
    if not name:
        return _render_manage("請填分類名稱。", 400)
    if len(name) > CATEGORY_NAME_MAX:
        return _render_manage(f"分類名稱最多 {CATEGORY_NAME_MAX} 個字，現在是 {len(name)} 個字。", 400)
    if FormCategory.query.filter_by(name=name).first():
        return _render_manage(f"已經有「{name}」這個分類。", 400)
    sort_order, problem = _sort_order(request.form.get("sort_order"), 0)
    if problem:
        return _render_manage(problem, 400)
    category = FormCategory(name=name, sort_order=sort_order, is_active=True)
    db.session.add(category)
    db.session.flush()
    audit_service.record(get_current_user(), "form_category.create", "form_category", category.id)
    # 到這一行才真的存進資料庫（前面都只是準備）
    db.session.commit()
    # 畫面上方跳出的提示訊息：要改字就改引號裡的中文
    flash(f"已新增分類「{name}」。")  # 12-01 走查：原本按了沒有任何提示
    return redirect(url_for("forms.staff_forms") + "#categories")


# ┌ 送出動作：按下「更新」類按鈕後的處理（屬於「檢查表單連結」頁面上的按鈕或表單；函式名 staff_category_update）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /staff/forms/categories/<int:category_id>
# │ 誰能用：科辦教職員（看上面的 @role_required）
# │ 畫面檔：app/templates/staff_forms.html
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、表單分類（FormCategory）、表單項目（FormItem）、系統設定（SystemSetting）
# │ 主要規則在：app/services/assistant_permissions.py 的 require()、app/services/audit_service.py 的 record()、app/services/certificate_service.py 的 can_approve()、app/services/form_library_service.py 的 broken_link_count()、app/services/form_source_agent.py 的 pending_items()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/staff_forms.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 F-11 檢查表單連結｜程式（送出動作）
@forms_bp.post("/staff/forms/categories/<int:category_id>")
@role_required("staff")
def staff_category_update(category_id):
    assistant_permissions.require(get_current_user(), "form_category")
    category = db.session.get(FormCategory, category_id)
    if not category:
        # 找不到這筆資料，顯示「找不到」（404）
        abort(404)
    name = request.form.get("name", "").strip()
    if not name:
        return _render_manage("分類名稱不能空白。", 400)
    if len(name) > CATEGORY_NAME_MAX:
        return _render_manage(f"分類名稱最多 {CATEGORY_NAME_MAX} 個字，現在是 {len(name)} 個字。", 400)
    sort_order, problem = _sort_order(request.form.get("sort_order"), category.sort_order)
    if problem:
        return _render_manage(problem, 400)
    duplicate = FormCategory.query.filter(FormCategory.name == name, FormCategory.id != category.id).first()
    if duplicate:
        return _render_manage(f"已經有「{name}」這個分類。", 400)
    category.name = name
    category.sort_order = sort_order
    category.is_active = bool(request.form.get("is_active"))
    audit_service.record(get_current_user(), "form_category.update", "form_category", category.id,
                         detail={"is_active": category.is_active})
    # 到這一行才真的存進資料庫（前面都只是準備）
    db.session.commit()
    return redirect(url_for("forms.staff_forms") + "#categories")


CATEGORY_NAME_MAX = 50       # form_categories.name 是 VARCHAR(50)
TITLE_MAX = 100              # form_items.title 是 VARCHAR(100)
DESCRIPTION_MAX = 2000       # form_items.description 是 TEXT，12-02 夜間走查（S1-06）訂上限
SORT_MAX = 999


def _sort_order(value, default):
    """12-02 夜間走查（S1-15、S1-16、CHF-06）：排序 -5、999999999999 都存，abc、1.5 默默變 0。
    只收空白（用預設）或 0～999 的整數；回傳（排序, 錯誤訊息）。"""
    text = (value or "").strip()
    if not text:
        return default, None
    if not text.isdigit() or int(text) > SORT_MAX:
        return default, f"排序只能填 0～{SORT_MAX} 的整數，現在是「{text[:20]}」。"
    return int(text), None


def _too_long(form):
    """12-02 夜間走查（S1-06、S2-06）：名稱以前超過 100 字默默截掉、說明沒有上限；超過就說明上限並留在原頁。"""
    title = form.get("title", "").strip()
    if len(title) > TITLE_MAX:
        return f"表單名稱最多 {TITLE_MAX} 個字，現在是 {len(title)} 個字。"
    description = form.get("description", "").strip()
    if len(description) > DESCRIPTION_MAX:
        return f"說明最多 {DESCRIPTION_MAX} 個字，現在是 {len(description)} 個字。"
    return None


def _render_detail(item, error=None, status=200):
    categories = FormCategory.query.order_by(FormCategory.sort_order, FormCategory.name).all()
    return render_template("staff_form_detail.html", user=get_current_user(), item=item,
                           categories=categories, error=error, link_labels=service.LINK_STATUS_LABELS,
                           can_approve=can_approve(get_current_user())), status


# ┌ 表單明細與版本
# │ 這是什麼：使用者打開就會看到的頁面
# │ 網址：GET /staff/forms/<int:item_id>
# │ 誰能用：科辦教職員（看上面的 @role_required）
# │ 畫面檔：app/templates/staff_form_detail.html
# │ 讀寫的資料表：表單分類（FormCategory）、表單項目（FormItem）
# │ 主要規則在：app/services/certificate_service.py 的 can_approve()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/staff_form_detail.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 F-13 表單明細與版本｜程式
@forms_bp.get("/staff/forms/<int:item_id>")
@role_required("staff")
def staff_detail(item_id):
    return _render_detail(_item_or_404(item_id))


# ┌ 送出動作：按下「更新」類按鈕後的處理（屬於「表單明細與版本」頁面上的按鈕或表單；函式名 staff_update）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /staff/forms/<int:item_id>
# │ 誰能用：科辦教職員（看上面的 @role_required）
# │ 畫面檔：app/templates/staff_form_detail.html
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、表單分類（FormCategory）、表單項目（FormItem）、系統設定（SystemSetting）
# │ 主要規則在：app/services/assistant_permissions.py 的 require()、app/services/audit_service.py 的 record()、app/services/certificate_service.py 的 can_approve()、app/services/form_library_service.py 的 clean_url()、app/services/form_library_service.py 的 set_source_url()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/staff_form_detail.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 F-13 表單明細與版本｜程式（送出動作）
@forms_bp.post("/staff/forms/<int:item_id>")
@role_required("staff")
def staff_update(item_id):
    assistant_permissions.require(get_current_user(), "form_manage")
    item = _item_or_404(item_id)
    form = request.form
    category = _category_from(form)
    title = form.get("title", "").strip()
    students, teachers = _audience(form)
    if not category or not title:
        return _render_detail(item, "分類與名稱都要填。", 400)
    too_long = _too_long(form)
    if too_long:
        return _render_detail(item, too_long, 400)
    if not (students or teachers):
        return _render_detail(item, "請至少勾選一個開放對象（學生或老師）。", 400)
    try:
        new_url = service.clean_url(form.get("source_url"))
    except service.LinkRejected as error:
        return _render_detail(item, str(error), 400)
    if not new_url and not item.latest_version:
        return _render_detail(item, "這份表單沒有檔案，連結不能清空；要拿掉連結請先上傳檔案。", 400)
    service.set_source_url(item, new_url)
    item.category, item.title = category, title
    item.description = form.get("description", "").strip() or None
    item.open_to_students, item.open_to_teachers = students, teachers
    audit_service.record(get_current_user(), "form.update", "form_item", item.id)
    # 到這一行才真的存進資料庫（前面都只是準備）
    db.session.commit()
    # 處理完跳到「表單明細與版本」（F-13）
    return redirect(url_for("forms.staff_detail", item_id=item.id))


# ┌ 送出動作：按下「新增」類按鈕後的處理（屬於「表單明細與版本」頁面上的按鈕或表單；函式名 staff_new_version）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /staff/forms/<int:item_id>/versions
# │ 誰能用：科辦教職員（看上面的 @role_required）
# │ 畫面檔：app/templates/staff_form_detail.html
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、表單分類（FormCategory）、表單項目（FormItem）、表單檔案版本（FormItemVersion）、系統設定（SystemSetting）、使用者帳號（User）
# │ 主要規則在：app/services/assistant_permissions.py 的 require()、app/services/audit_service.py 的 record()、app/services/certificate_service.py 的 can_approve()、app/services/form_library_service.py 的 add_version()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/staff_form_detail.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 F-13 表單明細與版本｜程式（送出動作）
@forms_bp.post("/staff/forms/<int:item_id>/versions")
@role_required("staff")
def staff_new_version(item_id):
    assistant_permissions.require(get_current_user(), "form_manage")
    item = _item_or_404(item_id)
    user = get_current_user()
    uploaded = request.files.get("file")
    if not uploaded or not uploaded.filename:
        return _render_detail(item, "請選擇新版本的檔案。", 400)
    try:
        version = service.add_version(item, uploaded.filename, uploaded.read(), user, note=request.form.get("note", ""))
    except service.UploadRejected as error:
        db.session.rollback()
        return _render_detail(_item_or_404(item_id), str(error), 400)
    audit_service.record(user, "form.new_version", "form_item", item.id, detail={"version_no": version.version_no})
    # 到這一行才真的存進資料庫（前面都只是準備）
    db.session.commit()
    # 處理完跳到「表單明細與版本」（F-13）
    return redirect(url_for("forms.staff_detail", item_id=item.id))


# ┌ 送出動作：按下「切換開關」類按鈕後的處理（屬於「表單明細與版本」頁面上的按鈕或表單；函式名 staff_toggle_publish）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /staff/forms/<int:item_id>/publish
# │ 誰能用：科辦教職員（看上面的 @role_required）
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、表單項目（FormItem）、系統設定（SystemSetting）
# │ 主要規則在：app/services/assistant_permissions.py 的 require()、app/services/audit_service.py 的 record()、app/services/certificate_service.py 的 can_approve()、app/services/form_source_agent.py 的 approve()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 F-13 表單明細與版本｜程式（送出動作）
@forms_bp.post("/staff/forms/<int:item_id>/publish")
@role_required("staff")
def staff_toggle_publish(item_id):
    assistant_permissions.require(get_current_user(), "form_manage")
    item = _item_or_404(item_id)
    action = request.form.get("action")
    if action not in ("unpublish", "republish"):
        # 送來的資料格式不對，顯示錯誤（400）
        abort(400)
    if action == "republish" and not can_approve(get_current_user()):
        # 沒有權限就擋下來，顯示「沒有權限」（403）
        abort(403)  # 重新上架也是上架，要主任或副主任
    if action == "republish" and not item.approved_at:
        agent.approve(item, get_current_user())
    item.is_published = action == "republish"
    audit_service.record(get_current_user(), f"form.{action}", "form_item", item.id)
    # 到這一行才真的存進資料庫（前面都只是準備）
    db.session.commit()
    # 處理完跳到「表單明細與版本」（F-13）
    return redirect(url_for("forms.staff_detail", item_id=item.id))


# ┌ 下載表單某一版
# │ 這是什麼：跟著主功能走的附屬網址（下載、授權回來、進度查詢或看原檔）
# │ 網址：GET /staff/forms/versions/<int:version_id>/download
# │ 誰能用：科辦教職員（看上面的 @role_required）
# │ 讀寫的資料表：表單檔案版本（FormItemVersion）、使用者帳號（User）
# │ 主要規則在：app/services/storage_service.py 的 local_path_or_none()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 F-14 下載表單某一版｜程式
@forms_bp.get("/staff/forms/versions/<int:version_id>/download")
@role_required("staff")
def staff_version_download(version_id):
    version = db.session.get(FormItemVersion, version_id)
    if not version:
        # 找不到這筆資料，顯示「找不到」（404）
        abort(404)
    return _send(version)
