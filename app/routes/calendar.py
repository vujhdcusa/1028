"""每個角色都能用的行事曆（老師、科辦、管理員）：自己新增行程、分類上色、依分類篩選。

學生有自己的招生時程頁（含招生日程與各校日期），打開這裡會轉過去。行程只有本人看得到。
"""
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


@calendar_bp.get("/calendar")
@role_required(*ROLES)
def page():
    user = get_current_user()
    if user.role == "student":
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
    return render_template(
        "calendar_page.html", user=user,
        month=schedule_month.build_month(events, month_first, selected_day, today),
        upcoming=schedule_month.upcoming(events, today),
        shown=shown, filter_args=filter_args,
        calendar_categories=categories, calendar_colors=student_calendar.COLORS,
        creatable_categories=student_calendar.CREATABLE, default_colors=student_calendar.DEFAULT_COLOR,
        calendar_view="calendar.page", calendar_save="calendar.event_save", calendar_delete="calendar.event_delete",
    )


@calendar_bp.post("/calendar/events")
@calendar_bp.post("/calendar/events/<int:event_id>")
@role_required(*ROLES)
def event_save(event_id=None):
    user = get_current_user()
    try:
        row = student_calendar.save_event(user, request.form, event_id)
    except ValueError as error:
        abort(400, description=str(error))
    if row is None:
        abort(404)
    flash("已儲存行程。")
    return _redirect(row.day)


@calendar_bp.post("/calendar/events/<int:event_id>/delete")
@role_required(*ROLES)
def event_delete(event_id):
    day = student_calendar.delete_event(get_current_user(), event_id)
    if day is None:
        abort(404)
    flash("已刪除行程。")
    return _redirect(day)
