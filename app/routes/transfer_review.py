
# 【這個檔案有哪些功能】報告時在 Antigravity 按 Ctrl+Shift+F 搜尋編號（例如 S-06）就能找到畫面、程式、資料表三層。
#   A-42 轉科案件（/admin/transfer-reviews）
#   F-29 轉科案件（/staff/transfer-reviews）
# 每個函式上方都有「┌ … 現場要改的話」說明：先看那段，再照著改。
# 提供管理員提案和科助、主任依序確認的轉科帳號審查入口。
from sqlalchemy.exc import IntegrityError
from flask import abort, redirect, render_template, request, url_for
from app.extensions import db
from app.models import TransferReviewCase
from app.routes.main import get_current_user, role_required
from app.services import assistant_permissions, transfer_review as service, staff_roles
from app.routes.admin import admin_bp
from app.routes.staff import staff_bp

# ┌ 轉科案件
# │ 這是什麼：使用者打開就會看到的頁面
# │ 網址：GET、POST /admin/transfer-reviews
# │ 誰能用：系統管理員（看上面的 @role_required）
# │ 畫面檔：app/templates/transfer_reviews.html
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、通知（Notification）、學生基本資料（StudentProfile）、轉學生抵免進度紀錄（TransferCreditRecord）、轉科審查案件（TransferReviewCase）、轉科審查歷程（TransferReviewEvent）、使用者帳號（User）
# │ 主要規則在：app/services/transfer_review.py 的 find_student()、app/services/transfer_review.py 的 submit()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/transfer_reviews.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 A-42 轉科案件｜程式
@admin_bp.route('/admin/transfer-reviews', methods=['GET','POST'])
@role_required('admin')
def transfer_reviews():
    error=None; found=None
    if request.method=='POST':
        try:
            service.submit(get_current_user(),request.form); db.session.commit()
            # 處理完跳到「轉科案件」（A-42）
            return redirect(url_for('admin.transfer_reviews'))
        except (ValueError, IntegrityError) as exc:
            db.session.rollback(); error=str(exc) if isinstance(exc,ValueError) else '資料已被其他操作建立，請重新查詢。'
    elif request.args.get('student_no'):
        try: found=service.find_student(request.args.get('student_no')) or False
        except ValueError as exc: error=str(exc)
    cases=TransferReviewCase.query.order_by(TransferReviewCase.id.desc()).all()
    return render_template('transfer_reviews.html',user=get_current_user(),cases=cases,error=error,found=found,query=request.args.get('student_no',''),admin=True), (400 if error else 200)

# ┌ 送出動作：按下「審閱」類按鈕後的處理（屬於「轉科案件」頁面上的按鈕或表單；函式名 transfer_review_resubmit）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /admin/transfer-reviews/<int:case_id>/resubmit
# │ 誰能用：系統管理員（看上面的 @role_required）
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、通知（Notification）、轉科審查案件（TransferReviewCase）、轉科審查歷程（TransferReviewEvent）、使用者帳號（User）
# │ 主要規則在：app/services/transfer_review.py 的 transition()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 A-42 轉科案件｜程式（送出動作）
@admin_bp.post('/admin/transfer-reviews/<int:case_id>/resubmit')
@role_required('admin')
def transfer_review_resubmit(case_id):
    return _transition(case_id,'resubmit')

# ┌ 送出動作：按下「撤回」類按鈕後的處理（屬於「轉科案件」頁面上的按鈕或表單；函式名 transfer_review_withdraw）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /admin/transfer-reviews/<int:case_id>/withdraw
# │ 誰能用：系統管理員（看上面的 @role_required）
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、通知（Notification）、轉科審查案件（TransferReviewCase）、轉科審查歷程（TransferReviewEvent）、使用者帳號（User）
# │ 主要規則在：app/services/transfer_review.py 的 transition()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 A-42 轉科案件｜程式（送出動作）
@admin_bp.post('/admin/transfer-reviews/<int:case_id>/withdraw')
@role_required('admin')
def transfer_review_withdraw(case_id):
    return _transition(case_id, 'withdraw')


# ┌ 轉科案件
# │ 這是什麼：使用者打開就會看到的頁面
# │ 網址：GET /staff/transfer-reviews
# │ 誰能用：科辦教職員（看上面的 @role_required）
# │ 畫面檔：app/templates/transfer_reviews.html
# │ 讀寫的資料表：系統設定（SystemSetting）、轉科審查案件（TransferReviewCase）
# │ 主要規則在：app/services/assistant_permissions.py 的 require()、app/services/staff_roles.py 的 is_assistant()、app/services/staff_roles.py 的 is_chief()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/transfer_reviews.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 F-29 轉科案件｜程式
@staff_bp.get('/staff/transfer-reviews')
@role_required('staff')
def transfer_reviews():
    user=get_current_user()
    if not (staff_roles.is_assistant(user) or staff_roles.is_chief(user)): abort(403)
    assistant_permissions.require(user, 'transfer_review')
    actionable_status = 'assistant_pending' if staff_roles.is_assistant(user) else 'chief_pending'
    cases = TransferReviewCase.query.order_by(TransferReviewCase.id.desc()).all()
    # 顯示畫面：app/templates/transfer_reviews.html
    return render_template('transfer_reviews.html', user=user, cases=cases, admin=False,
                           actionable_status=actionable_status)

# ┌ 送出動作：按下「審閱」類按鈕後的處理（屬於「轉科案件」頁面上的按鈕或表單；函式名 transfer_review_action）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /staff/transfer-reviews/<int:case_id>/<action>
# │ 誰能用：科辦教職員（看上面的 @role_required）
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、通知（Notification）、系統設定（SystemSetting）、轉科審查案件（TransferReviewCase）、轉科審查歷程（TransferReviewEvent）、使用者帳號（User）
# │ 主要規則在：app/services/assistant_permissions.py 的 require()、app/services/transfer_review.py 的 transition()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 F-29 轉科案件｜程式（送出動作）
@staff_bp.post('/staff/transfer-reviews/<int:case_id>/<action>')
@role_required('staff')
def transfer_review_action(case_id,action):
    assistant_permissions.require(get_current_user(), 'transfer_review')
    if action not in ('confirm','return'): abort(404)
    return _transition(case_id,action)

def _transition(case_id,action):
    try:
        service.transition(case_id,get_current_user(),action,request.form); db.session.commit()
    except PermissionError: db.session.rollback(); abort(403)
    except service.Conflict as exc: db.session.rollback(); abort(409,description=str(exc))
    except ValueError as exc: db.session.rollback(); abort(400,description=str(exc))
    return redirect(url_for('admin.transfer_reviews' if action in ('resubmit', 'withdraw') else 'staff.transfer_reviews'))
