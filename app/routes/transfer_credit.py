"""轉學生抵免進度：只做學生自行記錄與導師確認，不介接校方系統。"""

# 【這個檔案有哪些功能】報告時在 Antigravity 按 Ctrl+Shift+F 搜尋編號（例如 S-06）就能找到畫面、程式、資料表三層。
#   S-75 抵免進度（/student/transfer-credit）
# 每個函式上方都有「┌ … 現場要改的話」說明：先看那段，再照著改。

from datetime import date, datetime, timezone

from flask import Blueprint, abort, redirect, render_template, request, url_for

from app.extensions import db
from app.models import TransferCreditRecord, User
from app.routes.main import get_current_user, role_required
from app.routes.graduation import sync_after_commit
from app.services import input_guard
from app.services.teacher_scope import can_view_student


transfer_credit_bp = Blueprint("transfer_credit", __name__)

STATUS_LABELS = {
    "not_started": "尚未申請",
    "submitted": "已送出申請",
    "needs_documents": "需要補交資料",
    "completed": "本人記錄已完成",
}


# ┌ 抵免進度
# │ 這是什麼：使用者打開就會看到的頁面
# │ 網址：GET、POST /student/transfer-credit
# │ 誰能用：學生（看上面的 @role_required）
# │ 畫面檔：app/templates/student_transfer_credit.html
# │ 讀寫的資料表：轉學生抵免進度紀錄（TransferCreditRecord）
# │ 主要規則在：app/services/input_guard.py 的 parse_upcoming()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/student_transfer_credit.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 S-75 抵免進度｜程式
@transfer_credit_bp.route("/student/transfer-credit", methods=["GET", "POST"])
@role_required("student")
def student_transfer_credit():
    student = get_current_user()
    record = TransferCreditRecord.query.filter_by(student_id=student.id).first()
    error = None

    if request.method == "POST":
        status = request.form.get("status", "").strip()
        date_value = request.form.get("submitted_on", "").strip()
        missing_documents = request.form.get("missing_documents", "").strip()
        note = request.form.get("note", "").strip()
        if status not in STATUS_LABELS:
            # 送來的資料格式不對，顯示錯誤（400）
            abort(400, description="請選擇有效的申請狀態。")
        try:
            # 12-01 使用者：申請日期不能選已經過去的日子（只收今天起十年內）；原本存的日期不改可以照存
            submitted_on = input_guard.parse_upcoming(date_value, "申請日期",
                                                      keep=(record.submitted_on,) if record else ())
        except ValueError as error:
            abort(400, description=str(error))
        if len(missing_documents) > 1000 or len(note) > 2000:
            abort(400, description="備註或待補資料太長，請縮短後再儲存。")

        if record is None:
            record = TransferCreditRecord(student_id=student.id)
            db.session.add(record)
        changed = (
            record.status != status
            or record.submitted_on != submitted_on
            or record.missing_documents != missing_documents
            or record.note != note
        )
        record.status = status
        record.submitted_on = submitted_on
        record.missing_documents = missing_documents
        record.note = note
        if changed:
            record.teacher_confirmed = False
            record.teacher_id = None
            record.teacher_confirmed_at = None
        # 到這一行才真的存進資料庫（前面都只是準備）
        db.session.commit()
        sync_after_commit(student)
        # 處理完跳到「抵免進度」（S-75）
        return redirect(url_for("transfer_credit.student_transfer_credit", saved=1))

    # 顯示畫面：app/templates/student_transfer_credit.html
    return render_template(
        "student_transfer_credit.html",
        user=student,
        record=record,
        status_labels=STATUS_LABELS,
        saved=request.args.get("saved"),
        error=error,
    )


# ┌ 送出動作：按下「確認」類按鈕後的處理（屬於「抵免進度」頁面上的按鈕或表單；函式名 confirm_transfer_credit）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /teacher/students/<int:student_id>/transfer-credit/confirm
# │ 誰能用：導師（看上面的 @role_required）
# │ 讀寫的資料表：導師班級關係（ClassAdvisor）、學生基本資料（StudentProfile）、轉學生抵免進度紀錄（TransferCreditRecord）、使用者帳號（User）、使用者身分組（UserIdentity）
# │ 主要規則在：app/services/teacher_scope.py 的 can_view_student()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 S-75 抵免進度｜程式（送出動作）
@transfer_credit_bp.post("/teacher/students/<int:student_id>/transfer-credit/confirm")
@role_required("teacher")
def confirm_transfer_credit(student_id):
    # 沒有權限就擋下來，顯示「沒有權限」（403）
    abort(403, description="轉學抵免進度改由科主任或科辦確認（2026-11-19），導師可以查看結果。")
    teacher = get_current_user()
    student = db.session.get(User, student_id)
    if not student or not can_view_student(teacher, student):
        abort(403)
    record = TransferCreditRecord.query.filter_by(student_id=student.id).first()
    if not record:
        # 找不到這筆資料，顯示「找不到」（404）
        abort(404)
    if request.form.get("confirmed") == "1":
        record.teacher_confirmed = True
        record.teacher_id = teacher.id
        record.teacher_confirmed_at = datetime.now(timezone.utc)
    else:
        record.teacher_confirmed = False
        record.teacher_id = None
        record.teacher_confirmed_at = None
    # 到這一行才真的存進資料庫（前面都只是準備）
    db.session.commit()
    sync_after_commit(student)
    # 處理完跳到「學生個人資料（導師）」（T-10）
    return redirect(url_for("teacher.student_detail", student_id=student.id))
