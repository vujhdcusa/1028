"""畢業缺口案件：案件頁、角色動作、通知頁、學生詢問與管理員重新檢核。

GET 一律不建立案件、不改狀態、不寫事件、不發通知；
唯一例外是打開案件頁時，把本人指向該案件的未讀通知標為已讀。
"""

from datetime import datetime, timezone

from flask import Blueprint, abort, current_app, flash, redirect, render_template, request, url_for

from app.extensions import db
from app.models import GraduationCase, GraduationCaseEvent, Notification, User
from app.routes.main import get_current_user, role_required
from app.services import graduation_case_actions as actions
from app.services import graduation_case_service as case_service
from app.services import graduation_check_service as check

graduation_bp = Blueprint("graduation", __name__)

STATUS_LABELS = {
    "pending": "待處理", "in_progress": "處理中",
    "awaiting_verification": "待確認（舊案件）", "closed": "已結案",
}
ACTION_LABELS = {"note": "留言", "start": "開始處理", "close": "結案"}
EVENT_LABELS = {
    "created": "建立案件", "student_note": "學生留言", "teacher_note": "導師留言",
    "started": "開始處理", "submitted": "送出待核對", "recalculated": "重新計算",
    "auto_verify": "資料改善，待核對", "verified": "科辦確認改善", "rejected": "科辦退回",
    "closed_no_gap": "以查無缺口結案", "data_changed": "資料變動",
    "auto_closed": "重新對照後已無缺口，自動結案", "teacher_closed": "導師結案",
}  # submitted、auto_verify、verified、rejected、closed_no_gap 是 11-09 以前的舊事件，留著讓舊紀錄看得懂
CLOSE_REASON_LABELS = {"improved": "資料已改善", "no_gap": "查無缺口", "teacher": "導師確認", "answered": "已回覆"}
CASE_TYPE_LABELS = {"gap": "缺口", "data_needed": "資料不足", "inquiry": "詢問"}


@graduation_bp.app_context_processor
def inject_unread_notifications():
    """導覽列的未讀通知數（學生、導師、科辦、管理員）。"""
    user = get_current_user()
    if user is None or user.role not in ("student", "teacher", "staff", "admin"):  # 12-02：管理員收使用者回報通知
        return {}
    count = _visible_notifications(user).filter(Notification.read_at.is_(None)).count()
    return {"unread_notification_count": count}


def _visible_notifications(user):
    """本人看得到的通知。電子獎狀在「功能開關」隱藏時，獎狀通知不算未讀、也不列出（資料保留，打開後照舊顯示），
    免得科辦點了通知卻跳到「目前未開放」。"""
    from app.services import e_certificate_switch

    query = Notification.query.filter_by(recipient_id=user.id)
    if not e_certificate_switch.is_enabled():
        query = query.filter(~Notification.message.contains("電子獎狀"))
    return query


def _render_case(case, user, error=None, status=200):
    item_label = case_service.ITEM_LABELS.get(case.item, case.item)
    events = case.events.order_by(GraduationCaseEvent.id).all()
    inquiry = case.case_type == "inquiry"
    return render_template(
        "graduation_case.html", user=user, case=case, events=events, error=error,
        available=actions.available_actions(case, user), item_label=item_label,
        status_labels=STATUS_LABELS,
        action_labels={**ACTION_LABELS, "close": "已回覆，結案"} if inquiry else ACTION_LABELS,
        event_labels={**EVENT_LABELS, "verified": "科辦已處理"} if inquiry else EVENT_LABELS,
        close_reason_labels={**CLOSE_REASON_LABELS, "improved": "已處理"} if inquiry else CLOSE_REASON_LABELS,
        type_labels=CASE_TYPE_LABELS,
        remedy=check.REMEDY_TEXT.get(case.item) if case.case_type == "gap" else None,
        disclaimer=check.DISCLAIMER,
    ), status


@graduation_bp.get("/graduation/cases/<int:case_id>")
@role_required("student", "teacher", "staff")
def case_detail(case_id):
    case = db.session.get(GraduationCase, case_id)
    if case is None:
        abort(404)
    user = get_current_user()
    if not actions.can_view(case, user):
        abort(403)
    unread = (Notification.query.join(GraduationCaseEvent, Notification.event_id == GraduationCaseEvent.id)
              .filter(Notification.recipient_id == user.id, GraduationCaseEvent.case_id == case.id,
                      Notification.read_at.is_(None)).all())
    if unread:
        now = datetime.now(timezone.utc)
        for note in unread:
            note.read_at = now
        db.session.commit()
    return _render_case(case, user)[0]


@graduation_bp.post("/graduation/cases/<int:case_id>/actions")
@role_required("student", "teacher", "staff")
def case_action(case_id):
    case = db.session.get(GraduationCase, case_id)
    if case is None:
        abort(404)
    user = get_current_user()
    try:
        actions.perform(case, user, request.form.get("action", ""), request.form.get("note", ""))
        db.session.commit()
    except actions.CaseActionError as exc:
        db.session.rollback()
        case = db.session.get(GraduationCase, case_id)
        if not actions.can_view(case, user):
            abort(403)  # 不能看案件的人，不回傳案件內容
        body, status = _render_case(case, user, error=str(exc), status=exc.status_code)
        return body, status
    return redirect(url_for("graduation.case_detail", case_id=case_id))


@graduation_bp.post("/student/graduation-check/inquiry")
@role_required("student")
def create_inquiry():
    user = get_current_user()
    try:
        case = actions.create_inquiry(user, request.form.get("note", ""))
        db.session.commit()
    except actions.CaseActionError as exc:
        db.session.rollback()
        return render_template("student_input_error.html", message=str(exc),
                               back_url=url_for("student.graduation_check")), exc.status_code
    return redirect(url_for("graduation.case_detail", case_id=case.id))


def _ago(when):
    """「5 小時前」這種相對時間；超過 7 天就寫日期（台北時間）。"""
    if when is None:
        return ""
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    seconds = (datetime.now(timezone.utc) - when).total_seconds()
    if seconds < 60:
        return "剛剛"
    if seconds < 3600:
        return f"{int(seconds // 60)} 分鐘前"
    if seconds < 86400:
        return f"{int(seconds // 3600)} 小時前"
    if seconds < 86400 * 7:
        return f"{int(seconds // 86400)} 天前"
    from zoneinfo import ZoneInfo
    return when.astimezone(ZoneInfo("Asia/Taipei")).strftime("%Y-%m-%d")


def _notification_kind(row):
    """依內容分成幾種，給小圖示用。"""
    text = row.message or ""
    if row.case_id:
        return "case"
    if "獎狀" in text:
        return "award"
    if "二技" in text or "插大" in text or "校系" in text:
        return "school"
    if "自傳" in text or "備審" in text or "履歷" in text:
        return "file"
    return "bell"


def _notification_items(user, limit):
    """通知頁與鈴鐺小視窗共用的清單（11-29）。"""
    rows = _visible_notifications(user).order_by(Notification.id.desc()).limit(limit).all()
    items = []
    for row in rows:
        if row.case_id:
            href = url_for("graduation.case_detail", case_id=row.case_id)
            title = f"{row.case.number} {row.message}" if row.case else row.message
        else:
            href = url_for("graduation.notification_open", notification_id=row.id)
            title = row.message
        items.append({"href": href, "title": title, "ago": _ago(row.created_at), "unread": row.read_at is None,
                      "kind": _notification_kind(row), "id": row.id})
    return items


@graduation_bp.get("/notifications")
@role_required("student", "teacher", "staff", "admin")
def notifications():
    user = get_current_user()
    rows = _visible_notifications(user).order_by(Notification.id.desc()).limit(100).all()
    return render_template("notifications.html", user=user, rows=rows, items=_notification_items(user, 100))


@graduation_bp.get("/notifications/panel")
@role_required("student", "teacher", "staff", "admin")
def notifications_panel():
    """鈴鐺按下去彈出的小視窗（11-29）：只回傳最近 20 則的 HTML 片段，點了才抓，不拖慢每一頁。"""
    user = get_current_user()
    return render_template("partials/notification_panel.html", user=user, items=_notification_items(user, 20))


@graduation_bp.get("/notifications/<int:notification_id>/open")
@role_required("student", "teacher", "staff", "admin")
def notification_open(notification_id):
    """開啟非案件的通知（例如電子獎狀核准或退回）：標為已讀後轉到通知裡的站內網址。"""
    user = get_current_user()
    note = db.session.get(Notification, notification_id)
    if note is None or note.recipient_id != user.id:
        abort(404)
    if note.read_at is None:
        note.read_at = datetime.now(timezone.utc)
        db.session.commit()
    if note.case_id:
        return redirect(url_for("graduation.case_detail", case_id=note.case_id))
    link = note.link or ""
    # 只轉到站內路徑，避免被拿來轉址到外站
    if link.startswith("/") and not link.startswith("//") and "\\" not in link:
        return redirect(link)
    return redirect(url_for("graduation.notifications"))


@graduation_bp.post("/notifications/<int:notification_id>/dismiss")
@role_required("student")
def notification_dismiss(notification_id):
    """學生首頁的導師提醒按「關閉」：標為已讀、不再置頂；「全部通知」仍看得到，導師端會顯示學生已讀。"""
    user = get_current_user()
    note = db.session.get(Notification, notification_id)
    if note is None or note.recipient_id != user.id:
        abort(404)
    if note.read_at is None:
        note.read_at = datetime.now(timezone.utc)
        db.session.commit()
    return redirect(url_for("main.student_dashboard"))


@graduation_bp.post("/admin/graduation/recheck")
@role_required("admin")
def recheck():
    """重新對照全科（或指定學生）的畢業門檻。日期跨過專四下時要按一次，案件才會依新階段開立或結案。"""
    raw = request.form.get("student_id", "").strip()
    if raw:
        student = db.session.get(User, _parse_id(raw))
        if student is None or student.role != "student":
            abort(404)
        case_service.sync_student(student)
    else:
        case_service.sync_all()
    db.session.commit()
    flash(f"已重新對照 {student.display_name} 的畢業門檻。" if raw else "已重新對照全科學生的畢業門檻，有變動的學生會收到通知。")  # 12-01 走查
    return redirect(url_for("main.admin_settings") + "#admin-graduation")


@graduation_bp.post("/admin/graduation/check-dates")
@role_required("admin")
def save_check_dates():
    """管理員設定教務處兩次檢核日期與模擬今天。"""
    from app.services import check_dates
    try:
        check_dates.save(get_current_user(), request.form)
    except ValueError as exc:
        return redirect(url_for("main.admin_settings", check_dates_error=str(exc)) + "#admin-graduation")
    flash("已儲存檢核日期。")  # 12-01 走查：原本按了沒有任何提示
    return redirect(url_for("main.admin_settings") + "#admin-graduation")


def _parse_id(raw):
    """只接受 ASCII 數字的編號；其他（含全形、上標等 Unicode 數字）回傳 0，查無此人。"""
    if not (raw.isascii() and raw.isdigit()) or len(raw) > 18:
        return 0
    return int(raw)


def sync_after_commit(student):
    """主要資料已經提交後，再同步畢業缺口案件。

    同步失敗只回復同步這一段並記錄，原本的確認或儲存仍然有效，不讓使用者看到錯誤頁。
    """
    student_id = student.id
    try:
        case_service.sync_student(student)
        db.session.commit()
    except Exception:  # 同步是附帶動作，任何錯誤都不能讓已提交的主要動作看起來失敗
        db.session.rollback()
        current_app.logger.exception("畢業缺口同步失敗（學生 %s），主要資料已儲存", student_id)
