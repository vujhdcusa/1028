"""回報問題頁與管理員的使用者回報清單（2026-12-01）。說明見 app/services/feedback.py。"""

# 【這個檔案有哪些功能】報告時在 Antigravity 按 Ctrl+Shift+F 搜尋編號（例如 S-06）就能找到畫面、程式、資料表三層。
#   A-34 使用者回報（/admin/feedback）
#   C-12 回報問題（/feedback）
# 每個函式上方都有「┌ … 現場要改的話」說明：先看那段，再照著改。
from flask import Blueprint, abort, flash, redirect, render_template, request, url_for

from app.routes.main import get_current_user, role_required
from app.services import feedback, system_updates

feedback_bp = Blueprint("feedback", __name__)


def _safe_page(value):
    value = (value or "").strip()
    return value if value.startswith("/") and not value.startswith("//") and not value.startswith("/feedback") else ""


# ┌ 回報問題
# │ 這是什麼：使用者打開就會看到的頁面
# │ 網址：GET、POST /feedback
# │ 誰能用：學生、導師、科辦教職員、系統管理員（看上面的 @role_required）
# │ 畫面檔：app/templates/feedback.html
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、通知（Notification）、使用者帳號（User）
# │ 主要規則在：app/services/feedback.py 的 mine()、app/services/feedback.py 的 recipients()、app/services/feedback.py 的 submit()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/feedback.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 C-12 回報問題｜程式
@feedback_bp.route("/feedback", methods=["GET", "POST"])
@role_required("student", "teacher", "staff", "admin")
def page():
    user = get_current_user()
    error = None
    sent = request.args.get("sent")
    # 從系統更新公告按「回報這一項」過來時，先填好是哪一項（12-24）
    start = system_updates.report_start(request.args.get("update", type=int), request.args.get("item", type=int))
    form = {"category": "", "text": start, "page": _safe_page(request.args.get("from"))}
    if request.method == "POST":
        form = {"category": request.form.get("category", ""), "text": request.form.get("text", ""),
                "page": _safe_page(request.form.get("page"))}
        try:
            width = int(request.form.get("width") or 0) or None
        except ValueError:
            width = None
        try:
            report_id, mail = feedback.submit(user, form["category"], form["text"], form["page"], width,
                                              request.headers.get("User-Agent", ""))
            # 處理完跳到「回報問題」（C-12）
            return redirect(url_for("feedback.page", sent=report_id, mail=mail, **({"from": form["page"]} if form["page"] else {})))
        except feedback.FeedbackError as exc:
            error = str(exc)
    return render_template("feedback.html", user=user, form=form, error=error, sent=sent, mail=request.args.get("mail"),
                           categories=feedback.CATEGORIES, mine=feedback.mine(user), has_recipient=bool(feedback.recipients())), \
        (400 if error else 200)


# ┌ 使用者回報
# │ 這是什麼：使用者打開就會看到的頁面
# │ 網址：GET /admin/feedback
# │ 誰能用：系統管理員（看上面的 @role_required）
# │ 畫面檔：app/templates/admin_feedback.html
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、使用者帳號（User）
# │ 主要規則在：app/services/feedback.py 的 all_reports()、app/services/feedback.py 的 recipients()、app/services/filter_guard.py 的 reconcile()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/admin_feedback.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 A-34 使用者回報｜程式
@feedback_bp.get("/admin/feedback")
@role_required("admin")
def admin_list():
    from app.services import filter_guard
    reports = feedback.all_reports()
    # 12-02 篩選連動：網址帶了不存在的狀態就改回全部並說明（原本無聲顯示 0 則）
    wanted, note = filter_guard.reconcile(request.args.get("status", "").strip()[:20], set(feedback.STATUSES), label="狀態")
    if note:
        # 畫面上方跳出的提示訊息：要改字就改引號裡的中文
        flash(note, "warning")
    shown = [r for r in reports if not wanted or r["status"] == wanted]
    # 顯示畫面：app/templates/admin_feedback.html
    return render_template("admin_feedback.html", user=get_current_user(), reports=shown, total=len(reports),
                           statuses=feedback.STATUSES, wanted=wanted, role_names=feedback.ROLE_NAMES,
                           recipients=feedback.recipients(),
                           counts={s: sum(1 for r in reports if r["status"] == s) for s in feedback.STATUSES})


# ┌ 送出動作：處理頁面送出的資料（屬於「使用者回報」頁面上的按鈕或表單；函式名 admin_status）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /admin/feedback/<int:report_id>/status
# │ 誰能用：系統管理員（看上面的 @role_required）
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）
# │ 主要規則在：app/services/feedback.py 的 set_status()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 A-34 使用者回報｜程式（送出動作）
@feedback_bp.post("/admin/feedback/<int:report_id>/status")
@role_required("admin")
def admin_status(report_id):
    if not feedback.set_status(report_id, request.form.get("status", ""), get_current_user()):
        # 送來的資料格式不對，顯示錯誤（400）
        abort(400)
    return redirect(url_for("feedback.admin_list", status=request.args.get("status", "")) + f"#feedback-{report_id}")
