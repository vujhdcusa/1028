"""每個角色都能用的行事曆（老師、科辦、管理員）：自己新增行程、分類上色、依分類篩選。

學生有自己的招生時程頁（含招生日程與各校日期），打開這裡會轉過去。行程只有本人看得到。
"""

# 【這個檔案有哪些功能】報告時在 Antigravity 按 Ctrl+Shift+F 搜尋編號（例如 S-06）就能找到畫面、程式、資料表三層。
#   C-07 行事曆（/calendar）
# 每個函式上方都有「┌ … 現場要改的話」說明：先看那段，再照著改。
from datetime import datetime, timezone

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for

from app.routes.main import get_current_user, role_required
from app.services import calendar_feed, schedule_month, student_calendar

calendar_bp = Blueprint("calendar", __name__)
ROLES = ("student", "teacher", "staff", "admin")


def _redirect(day):
    _shown, filter_args = student_calendar.filter_state(request.form, student_calendar.categories_for(get_current_user()))
    return redirect(url_for("calendar.page", month=day.strftime("%Y-%m"), day=day.isoformat(),
                            _anchor="month-detail", **filter_args))


# ┌ 行事曆
# │ 這是什麼：使用者打開就會看到的頁面
# │ 網址：GET /calendar
# │ 畫面檔：app/templates/calendar_page.html
# │ 讀寫的資料表：招生時程（AdmissionScheduleEvent）、公告（Announcement）、學生行事曆（StudentCalendarEvent）、系統設定（SystemSetting）、學期回顧（TermReview）、學期回顧建議（TermReviewSuggestion）
# │ 主要規則在：app/services/schedule_month.py 的 build_month()、app/services/schedule_month.py 的 default_month()、app/services/schedule_month.py 的 parse_day()、app/services/schedule_month.py 的 parse_month()、app/services/schedule_month.py 的 upcoming()、app/services/student_calendar.py 的 categories_for()……
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/calendar_page.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 C-07 行事曆｜程式
@calendar_bp.get("/calendar")
@role_required(*ROLES)
def page():
    user = get_current_user()
    if user.role == "student":
        # 處理完跳到「升學時程」（S-50）
        return redirect(url_for("student.schedule", **request.args.to_dict(flat=False)))
    categories = student_calendar.categories_for(user)
    shown, filter_args = student_calendar.filter_state(request.args, categories)
    events = [e for e in student_calendar.staff_events(user) if e["category"] in shown]
    today = datetime.now(timezone(calendar_feed.TAIPEI)).date()
    selected_day = schedule_month.parse_day(request.args.get("day"))
    month_first = (schedule_month.parse_month(request.args.get("month"))
                   or (selected_day.replace(day=1) if selected_day else schedule_month.default_month(events, today)))
    if selected_day and selected_day.replace(day=1) != month_first:
        selected_day = None
    # 顯示畫面：app/templates/calendar_page.html
    return render_template(
        "calendar_page.html", user=user,
        month=schedule_month.build_month(events, month_first, selected_day, today),
        upcoming=schedule_month.upcoming(events, today),
        shown=shown, filter_args=filter_args,
        calendar_categories=categories, calendar_colors=student_calendar.COLORS,
        creatable_categories=student_calendar.CREATABLE, default_colors=student_calendar.DEFAULT_COLOR,
        calendar_view="calendar.page", calendar_save="calendar.event_save", calendar_delete="calendar.event_delete",
    )


# ┌ 送出動作：按下「儲存」類按鈕後的處理（屬於「行事曆」頁面上的按鈕或表單；函式名 event_save）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /calendar/events/<int:event_id>；POST /calendar/events
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、學生行事曆（StudentCalendarEvent）
# │ 主要規則在：app/services/student_calendar.py 的 categories_for()、app/services/student_calendar.py 的 filter_state()、app/services/student_calendar.py 的 save_event()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 C-07 行事曆｜程式（送出動作）
@calendar_bp.post("/calendar/events")
@calendar_bp.post("/calendar/events/<int:event_id>")
@role_required(*ROLES)
def event_save(event_id=None):
    user = get_current_user()
    try:
        row = student_calendar.save_event(user, request.form, event_id)
    except ValueError as error:
        # 送來的資料格式不對，顯示錯誤（400）
        abort(400, description=str(error))
    if row is None:
        # 找不到這筆資料，顯示「找不到」（404）
        abort(404)
    # 畫面上方跳出的提示訊息：要改字就改引號裡的中文
    flash("已儲存行程。")
    return _redirect(row.day)


# ┌ 送出動作：按下「刪除」類按鈕後的處理（屬於「行事曆」頁面上的按鈕或表單；函式名 event_delete）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /calendar/events/<int:event_id>/delete
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、學生行事曆（StudentCalendarEvent）
# │ 主要規則在：app/services/student_calendar.py 的 categories_for()、app/services/student_calendar.py 的 delete_event()、app/services/student_calendar.py 的 filter_state()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 C-07 行事曆｜程式（送出動作）
@calendar_bp.post("/calendar/events/<int:event_id>/delete")
@role_required(*ROLES)
def event_delete(event_id):
    day = student_calendar.delete_event(get_current_user(), event_id)
    if day is None:
        # 找不到這筆資料，顯示「找不到」（404）
        abort(404)
    # 畫面上方跳出的提示訊息：要改字就改引號裡的中文
    flash("已刪除行程。")
    return _redirect(day)
