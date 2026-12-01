"""二技公告（UC-25）頁面：學生、導師、科辦閱讀；導師提醒；管理員擬稿、發布、下架。

規則都在 services/announcement_service.py。二技公告的截止日只從 Agent 核准的日程帶出；
2026-11-27 起科主任、副主任、科助可發布校內公告並自己填日期，發布後進對象角色的行事曆。
"""
from flask import Blueprint, abort, redirect, render_template, request, url_for

from app.extensions import db
from app.models import Announcement
from app.routes.main import get_current_user, role_required
from app.services import announcement_service as service

announcement_bp = Blueprint("announcement", __name__)


@announcement_bp.app_context_processor
def _home_helpers():
    """首頁用 {% include "partials/announcement_home.html" %} 取最新公告與科辦截止卡，不必改各首頁的路由函式。"""
    return {"announcement_home": service.home_summary}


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


@announcement_bp.get("/news/<int:announcement_id>")
def public_detail(announcement_id):
    """首頁公開公告（2026-11-25）：不用登入；只有勾了「公開在首頁」且已發布的看得到，其他一律 404。"""
    announcement = db.session.get(Announcement, announcement_id)
    if not service.is_public(announcement):
        abort(404)
    return render_template("announcement_public.html", announcement=announcement,
                           dates=service.key_dates(announcement))


@announcement_bp.post("/announcements/<int:announcement_id>/remind")
@role_required("teacher")
def remind(announcement_id):
    """導師按「提醒這些學生」：自己班上四、五年級的學生各收到一則站內通知，寫進操作紀錄。"""
    user = get_current_user()
    announcement = _readable_or_404(announcement_id, user)
    try:
        count = service.remind_students(announcement, user)
    except service.AlreadyReminded as exc:
        # 12-02 第二輪：「已經提醒過」留在公告頁顯示，不跳整頁錯誤
        return redirect(url_for("announcement.detail", announcement_id=announcement.id, message=str(exc)))
    except ValueError as exc:
        abort(400, description=str(exc))
    return redirect(url_for("announcement.detail", announcement_id=announcement.id, message=f"已提醒 {count} 位學生"))


# ---- 管理員（二技公告）與科主任、副主任、科助（校內公告，2026-11-27）----
# 兩邊共用同一組畫面與規則；科辦只看得到、改得到校內公告。

def _manager():
    user = get_current_user()
    if not service.can_manage(user):
        abort(403)
    return user


def _ep(user):
    """模板用的網址與標籤：管理員在升學管道與簡章 Agent 底下，主任在科辦側欄「發布公告」。"""
    side = "staff" if user.role == "staff" else "admin"
    return {"list": f"announcement.{side}_list", "new": f"announcement.{side}_new",
            "edit": f"announcement.{side}_edit", "withdraw": f"announcement.{side}_withdraw",
            "is_chief": side == "staff",
            "back": url_for("main.staff_dashboard") if side == "staff" else url_for("admin.agent_home"),
            "back_label": "科辦工作台" if side == "staff" else "升學管道與簡章 Agent",
            "nav": "發布公告" if side == "staff" else "升學管道與簡章 Agent",
            "title": "校內公告" if side == "staff" else "二技公告"}


def _announcement_or_404(announcement_id, user=None):
    announcement = db.session.get(Announcement, announcement_id)
    if announcement is None or (user is not None and user.role == "staff" and announcement.kind != service.DEPT):
        abort(404)
    # 12-02 走查第 35 項：管理員端是「二技公告管理」，不能編輯或下架主任的校內公告
    if user is not None and user.role == "admin" and announcement.kind == service.DEPT:
        abort(404)
    return announcement


def _form_values():
    picked = request.form.getlist("audience")
    return (request.form.get("title", "").strip(), request.form.get("body", "").strip(),
            [role for role in service.READER_ROLES + (service.PUBLIC,) if role in picked])


def _date_values():
    """只有校內公告（科辦）可以自己填日期；二技公告的日期只從核准的日程帶出（11-09 使用者決定）。"""
    if get_current_user().role != "staff":
        return "", ""
    return request.form.get("event_start", ""), request.form.get("event_end", "")


def _values(title, body, audience, start="", end=""):
    return {"title": title, "body": body, "audience": audience, "event_start": start or "", "event_end": end or ""}


def _list():
    user = _manager()
    query = Announcement.query
    if user.role == "staff":
        query = query.filter_by(kind=service.DEPT)
    else:  # 12-02 走查第 35 項：管理員只列二技公告，校內公告由主任、科助管理
        query = query.filter(Announcement.kind != service.DEPT)
    rows = query.order_by(Announcement.created_at.desc(), Announcement.id.desc()).all()
    groups = {status: [row for row in rows if row.status == status] for status in ("draft", "published", "withdrawn")}
    return render_template("admin_announcements.html", user=user, groups=groups, ep=_ep(user),
                           message=request.args.get("message"), error=request.args.get("error"))


def _new():
    user = _manager()
    ep = _ep(user)
    if request.method == "POST":
        title, body, audience = _form_values()
        start_text, end_text = _date_values()
        try:
            start, end = service.parse_dates(start_text, end_text)
            announcement = service.create_manual(title, body, audience, user, start, end)
        except ValueError as exc:
            return render_template("admin_announcement_form.html", user=user, announcement=None, error=str(exc), ep=ep,
                                   values=_values(title, body, audience, start_text, end_text))
        return redirect(url_for(ep["edit"], announcement_id=announcement.id))
    return render_template("admin_announcement_form.html", user=user, announcement=None, ep=ep,
                           values=_values("", "", []))  # 12-02 第二輪走查：原本預設三個都勾，照預設發布會通知全部學生；改成自己選


def _edit(announcement_id):
    """只能改草稿。二技公告的截止日由已核准的日程帶出（11-09 使用者決定）；科辦公告可自己填日期（11-27）。"""
    user = _manager()
    ep = _ep(user)
    announcement = _announcement_or_404(announcement_id, user)
    if announcement.status != "draft":
        return redirect(url_for(ep["list"], error="已發布或已下架的公告不能再修改"))
    if request.method == "POST":
        title, body, audience = _form_values()
        start_text, end_text = _date_values()
        error = None
        if not title or not [role for role in audience if role in service.READER_ROLES]:
            error = "標題和對象都要填"
        elif request.form.get("action") == "publish" and not body:
            error = "公告內容是空的，填好內容再發布（只存草稿可以先空著）。"
        else:
            try:
                service.check_lengths(title, body)
                start, end = service.parse_dates(start_text, end_text,
                                                 keep=(announcement.event_start, announcement.event_end))
            except ValueError as exc:
                error = str(exc)
        if error:
            return render_template("admin_announcement_form.html", user=user, announcement=announcement, ep=ep,
                                   error=error, values=_values(title, body, audience, start_text, end_text),
                                   dates=service.key_dates(announcement))
        announcement.title, announcement.body, announcement.audience = title, body, service.audience_value(audience)
        if not announcement.channel:
            announcement.event_start, announcement.event_end = start, end
        db.session.commit()
        if request.form.get("action") == "publish":
            count = service.publish(announcement, user)
            return redirect(url_for(ep["list"], message=f"已發布「{title}」，通知 {count} 人"))
        return redirect(url_for(ep["list"], message=f"已存草稿「{title}」"))
    return render_template("admin_announcement_form.html", user=user, announcement=announcement, ep=ep,
                           values=_values(announcement.title, announcement.body, sorted(announcement.audience_roles),
                                          announcement.event_start and announcement.event_start.isoformat(),
                                          announcement.event_end and announcement.event_end.isoformat()),
                           dates=service.key_dates(announcement), message=request.args.get("message"))


def _withdraw(announcement_id):
    user = _manager()
    ep = _ep(user)
    announcement = _announcement_or_404(announcement_id, user)
    try:
        service.withdraw(announcement, user)
    except ValueError as exc:
        return redirect(url_for(ep["list"], error=str(exc)))
    return redirect(url_for(ep["list"], message=f"已下架「{announcement.title}」"))


announcement_bp.add_url_rule("/admin/announcements", "admin_list", role_required("admin")(_list))
announcement_bp.add_url_rule("/admin/announcements/new", "admin_new", role_required("admin")(_new), methods=["GET", "POST"])
announcement_bp.add_url_rule("/admin/announcements/<int:announcement_id>/edit", "admin_edit",
                             role_required("admin")(_edit), methods=["GET", "POST"])
announcement_bp.add_url_rule("/admin/announcements/<int:announcement_id>/withdraw", "admin_withdraw",
                             role_required("admin")(_withdraw), methods=["POST"])
announcement_bp.add_url_rule("/staff/announcements", "staff_list", role_required("staff")(_list))
announcement_bp.add_url_rule("/staff/announcements/new", "staff_new", role_required("staff")(_new), methods=["GET", "POST"])
announcement_bp.add_url_rule("/staff/announcements/<int:announcement_id>/edit", "staff_edit",
                             role_required("staff")(_edit), methods=["GET", "POST"])
announcement_bp.add_url_rule("/staff/announcements/<int:announcement_id>/withdraw", "staff_withdraw",
                             role_required("staff")(_withdraw), methods=["POST"])
