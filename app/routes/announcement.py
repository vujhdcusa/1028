"""二技公告（UC-25）頁面：學生、導師、科辦閱讀；導師提醒；管理員擬稿、發布、下架。

規則都在 services/announcement_service.py。截止日只從 Agent 核准的日程帶出，這裡沒有任何輸入日期的欄位。
"""
from flask import Blueprint, abort, redirect, render_template, request, url_for

from app.extensions import db
from app.models import Announcement
from app.routes.main import get_current_user, role_required
from app.services import announcement_service as service

announcement_bp = Blueprint("announcement", __name__)


def _readable_or_404(announcement_id, user):
    announcement = db.session.get(Announcement, announcement_id)
    if not service.can_read(user, announcement):
        abort(404)
    return announcement


@announcement_bp.get("/announcements")
@role_required("student", "teacher", "staff")
def index():
    user = get_current_user()
    rows = service.visible_for(user)
    return render_template("announcements.html", user=user, rows=rows, unread=service.unread_ids(user, rows))


@announcement_bp.get("/announcements/<int:announcement_id>")
@role_required("student", "teacher", "staff")
def detail(announcement_id):
    user = get_current_user()
    announcement = _readable_or_404(announcement_id, user)
    service.mark_read(announcement, user)
    targets = service.teacher_targets(user) if user.role == "teacher" else None
    return render_template("announcement_detail.html", user=user, announcement=announcement,
                           dates=service.key_dates(announcement), targets=targets,
                           message=request.args.get("message"))


@announcement_bp.post("/announcements/<int:announcement_id>/remind")
@role_required("teacher")
def remind(announcement_id):
    """導師按「提醒這些學生」：自己班上四、五年級的學生各收到一則站內通知，寫進操作紀錄。"""
    user = get_current_user()
    announcement = _readable_or_404(announcement_id, user)
    try:
        count = service.remind_students(announcement, user)
    except ValueError as exc:
        abort(400, description=str(exc))
    return redirect(url_for("announcement.detail", announcement_id=announcement.id, message=f"已提醒 {count} 位學生"))
