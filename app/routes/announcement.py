"""二技公告（UC-25）頁面：學生、導師、科辦閱讀；導師提醒；管理員擬稿、發布、下架。

規則都在 services/announcement_service.py。二技公告的截止日只從 Agent 核准的日程帶出；
2026-11-27 起科主任、副主任、科助可發布校內公告並自己填日期，發布後進對象角色的行事曆。
"""

# 【這個檔案有哪些功能】報告時在 Antigravity 按 Ctrl+Shift+F 搜尋編號（例如 S-06）就能找到畫面、程式、資料表三層。
#   A-31 管理二技公告（/admin/announcements）
#   A-32 新增公告（管理員）（/admin/announcements/new）
#   A-33 修改公告（管理員）（/admin/announcements/<int:announcement_id>/edit）
#   C-03 二技公告（/announcements）
#   C-04 公告內容（/announcements/<int:announcement_id>）
#   C-05 首頁公開公告（/news/<int:announcement_id>）
#   F-01 發布公告（/staff/announcements）
#   F-02 新增公告（/staff/announcements/new）
#   F-03 修改公告（/staff/announcements/<int:announcement_id>/edit）
# 每個函式上方都有「┌ … 現場要改的話」說明：先看那段，再照著改。
from flask import Blueprint, abort, redirect, render_template, request, url_for

from app.extensions import db
from app.models import Announcement
from app.routes.main import get_current_user, role_required
from app.services import announcement_service as service
from app.services import once_message, staff_roles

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


# ┌ 二技公告
# │ 這是什麼：使用者打開就會看到的頁面
# │ 網址：GET /announcements
# │ 誰能用：學生、導師、科辦教職員（看上面的 @role_required）
# │ 畫面檔：app/templates/announcements.html
# │ 讀寫的資料表：公告（Announcement）、公告已讀紀錄（AnnouncementRead）
# │ 主要規則在：app/services/announcement_service.py 的 unread_ids()、app/services/announcement_service.py 的 visible_for()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/announcements.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 C-03 二技公告｜程式
@announcement_bp.get("/announcements")
@role_required("student", "teacher", "staff")
def index():
    user = get_current_user()
    rows = service.visible_for(user)
    # 顯示畫面：app/templates/announcements.html
    return render_template("announcements.html", user=user, rows=rows, unread=service.unread_ids(user, rows))


# ┌ 公告內容
# │ 這是什麼：使用者打開就會看到的頁面
# │ 網址：GET /announcements/<int:announcement_id>
# │ 誰能用：學生、導師、科辦教職員（看上面的 @role_required）
# │ 畫面檔：app/templates/announcement_detail.html
# │ 讀寫的資料表：招生時程（AdmissionScheduleEvent）、公告（Announcement）、公告已讀紀錄（AnnouncementRead）、導師班級關係（ClassAdvisor）、通知（Notification）、學生基本資料（StudentProfile）、學生升學目標（StudentTarget）、使用者帳號（User）、使用者身分組（UserIdentity）
# │ 主要規則在：app/services/announcement_service.py 的 can_read()、app/services/announcement_service.py 的 key_dates()、app/services/announcement_service.py 的 mark_read()、app/services/announcement_service.py 的 teacher_targets()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/announcement_detail.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 C-04 公告內容｜程式
@announcement_bp.get("/announcements/<int:announcement_id>")
@role_required("student", "teacher", "staff")
def detail(announcement_id):
    user = get_current_user()
    announcement = _readable_or_404(announcement_id, user)
    service.mark_read(announcement, user)
    targets = service.teacher_targets(user) if user.role == "teacher" else None
    # 顯示畫面：app/templates/announcement_detail.html
    return render_template("announcement_detail.html", user=user, announcement=announcement,
                           dates=service.key_dates(announcement), targets=targets,
                           message=once_message.take("message"))


# ┌ 首頁公開公告
# │ 這是什麼：使用者打開就會看到的頁面；首頁公開公告（2026-11-25）：不用登入；只有勾了「公開在首頁」且已發布的看得到，其他一律 404。
# │ 網址：GET /news/<int:announcement_id>
# │ 畫面檔：app/templates/announcement_public.html
# │ 讀寫的資料表：招生時程（AdmissionScheduleEvent）、公告（Announcement）
# │ 主要規則在：app/services/announcement_service.py 的 is_public()、app/services/announcement_service.py 的 key_dates()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/announcement_public.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 C-05 首頁公開公告｜程式
@announcement_bp.get("/news/<int:announcement_id>")
def public_detail(announcement_id):
    """首頁公開公告（2026-11-25）：不用登入；只有勾了「公開在首頁」且已發布的看得到，其他一律 404。"""
    announcement = db.session.get(Announcement, announcement_id)
    if not service.is_public(announcement):
        # 找不到這筆資料，顯示「找不到」（404）
        abort(404)
    # 顯示畫面：app/templates/announcement_public.html
    return render_template("announcement_public.html", announcement=announcement,
                           dates=service.key_dates(announcement))


# ┌ 送出動作：導師按「提醒這些學生」：自己班上四、五年級的學生各收到一則站內通知，寫進操作紀錄。（屬於「公告內容」頁面上的按鈕或表單；函式名 remind）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /announcements/<int:announcement_id>/remind
# │ 誰能用：導師（看上面的 @role_required）
# │ 讀寫的資料表：公告（Announcement）、操作稽核紀錄（AuditLog）、導師班級關係（ClassAdvisor）、通知（Notification）、學生基本資料（StudentProfile）、學生升學目標（StudentTarget）、使用者帳號（User）、使用者身分組（UserIdentity）
# │ 主要規則在：app/services/announcement_service.py 的 can_read()、app/services/announcement_service.py 的 remind_students()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 C-04 公告內容｜程式（送出動作）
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
        once_message.put(str(exc))
        return redirect(url_for("announcement.detail", announcement_id=announcement.id))
    except ValueError as exc:
        # 送來的資料格式不對，顯示錯誤（400）
        abort(400, description=str(exc))
    # 處理完跳到「公告內容」（C-04）
    once_message.put(f"已提醒 {count} 位學生")
    return redirect(url_for("announcement.detail", announcement_id=announcement.id))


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
            # 12-28 大測試 F-23：主任、副主任的首頁標題是「主任工作台」，返回連結跟著叫
            "back_label": ("主任工作台" if staff_roles.is_chief(user) else "科辦工作台") if side == "staff" else "升學管道與簡章 Agent",
            "nav": "發布公告" if side == "staff" else "升學管道與簡章 Agent",
            "title": "校內公告" if side == "staff" else "二技公告"}


def _announcement_or_404(announcement_id, user=None):
    announcement = db.session.get(Announcement, announcement_id)
    if announcement is None or (user is not None and user.role == "staff" and announcement.kind != service.DEPT):
        abort(404)
    # 12-02 走查第 35 項：管理員端是「二技公告管理」，不能編輯或下架主任的校內公告
    if announcement.kind == service.SYSTEM or user is not None and user.role == "admin" and announcement.kind == service.DEPT:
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


# ┌ 管理二技公告 ／ 發布公告
# │ 這是什麼：使用者打開就會看到的頁面
# │ 網址：GET /admin/announcements；GET /staff/announcements
# │ 畫面檔：app/templates/admin_announcements.html
# │ 讀寫的資料表：公告（Announcement）
# │ 主要規則在：app/services/announcement_service.py 的 can_manage()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/admin_announcements.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 A-31 管理二技公告、F-01 發布公告｜程式
def _list():
    user = _manager()
    query = Announcement.query
    if user.role == "staff":
        query = query.filter_by(kind=service.DEPT)
    else:  # 12-02 走查第 35 項：管理員只列二技公告，校內公告由主任、科助管理
        query = query.filter(Announcement.kind.notin_((service.DEPT, service.SYSTEM)))
    rows = query.order_by(Announcement.created_at.desc(), Announcement.id.desc()).all()
    groups = {status: [row for row in rows if row.status == status] for status in ("draft", "published", "withdrawn")}
    # 顯示畫面：app/templates/admin_announcements.html
    return render_template("admin_announcements.html", user=user, groups=groups, ep=_ep(user),
                           message=once_message.take("message"), error=once_message.take("error"))  # 12-28 F-22：不從網址讀


# ┌ 新增公告（管理員） ／ 新增公告
# │ 這是什麼：使用者打開就會看到的頁面
# │ 網址：GET、POST /admin/announcements/new；GET、POST /staff/announcements/new
# │ 畫面檔：app/templates/admin_announcement_form.html
# │ 讀寫的資料表：公告（Announcement）
# │ 主要規則在：app/services/announcement_service.py 的 can_manage()、app/services/announcement_service.py 的 create_manual()、app/services/announcement_service.py 的 parse_dates()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/admin_announcement_form.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 A-32 新增公告（管理員）、F-02 新增公告｜程式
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
            # 顯示畫面：app/templates/admin_announcement_form.html
            return render_template("admin_announcement_form.html", user=user, announcement=None, error=str(exc), ep=ep,
                                   values=_values(title, body, audience, start_text, end_text))
        return redirect(url_for(ep["edit"], announcement_id=announcement.id))
    # 顯示畫面：app/templates/admin_announcement_form.html
    return render_template("admin_announcement_form.html", user=user, announcement=None, ep=ep,
                           values=_values("", "", []))  # 12-02 第二輪走查：原本預設三個都勾，照預設發布會通知全部學生；改成自己選


# ┌ 修改公告（管理員） ／ 修改公告
# │ 這是什麼：使用者打開就會看到的頁面；只能改草稿。二技公告的截止日由已核准的日程帶出（11-09 使用者決定）；科辦公告可自己填日期（11-27）。
# │ 網址：GET、POST /admin/announcements/<int:announcement_id>/edit；GET、POST /staff/announcements/<int:announcement_id>/edit
# │ 畫面檔：app/templates/admin_announcement_form.html
# │ 讀寫的資料表：招生時程（AdmissionScheduleEvent）、公告（Announcement）、操作稽核紀錄（AuditLog）、通知（Notification）、使用者帳號（User）
# │ 主要規則在：app/services/announcement_service.py 的 audience_value()、app/services/announcement_service.py 的 can_manage()、app/services/announcement_service.py 的 check_lengths()、app/services/announcement_service.py 的 key_dates()、app/services/announcement_service.py 的 parse_dates()、app/services/announcement_service.py 的 publish()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/admin_announcement_form.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 A-33 修改公告（管理員）、F-03 修改公告｜程式
def _edit(announcement_id):
    """只能改草稿。二技公告的截止日由已核准的日程帶出（11-09 使用者決定）；科辦公告可自己填日期（11-27）。"""
    user = _manager()
    ep = _ep(user)
    announcement = _announcement_or_404(announcement_id, user)
    # 12-28 大測試 F-21：已發布、已下架的公告原本點不進去；現在可以打開看全文與對象（唯讀），送出修改照舊擋下。
    readonly = announcement.status != "draft"
    if readonly and request.method == "POST":
        once_message.put("已發布或已下架的公告不能再修改", "error")
        return redirect(url_for(ep["list"]))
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
            # 顯示畫面：app/templates/admin_announcement_form.html
            return render_template("admin_announcement_form.html", user=user, announcement=announcement, ep=ep,
                                   error=error, values=_values(title, body, audience, start_text, end_text),
                                   dates=service.key_dates(announcement))
        announcement.title, announcement.body, announcement.audience = title, body, service.audience_value(audience)
        if not announcement.channel:
            announcement.event_start, announcement.event_end = start, end
        # 到這一行才真的存進資料庫（前面都只是準備）
        db.session.commit()
        if request.form.get("action") == "publish":
            count = service.publish(announcement, user)
            once_message.put(f"已發布「{title}」，通知 {count} 人")
            return redirect(url_for(ep["list"]))
        once_message.put(f"已存草稿「{title}」")
        return redirect(url_for(ep["list"]))
    # 顯示畫面：app/templates/admin_announcement_form.html
    return render_template("admin_announcement_form.html", user=user, announcement=announcement, ep=ep,
                           values=_values(announcement.title, announcement.body, sorted(announcement.audience_roles),
                                          announcement.event_start and announcement.event_start.isoformat(),
                                          announcement.event_end and announcement.event_end.isoformat()),
                           dates=service.key_dates(announcement), message=once_message.take("message"),
                           readonly=readonly)


# ┌ 送出動作：按下「撤回」類按鈕後的處理（屬於「修改公告（管理員）」頁面上的按鈕或表單；函式名 _withdraw）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /admin/announcements/<int:announcement_id>/withdraw；POST /staff/announcements/<int:announcement_id>/withdraw
# │ 讀寫的資料表：公告（Announcement）、操作稽核紀錄（AuditLog）、通知（Notification）
# │ 主要規則在：app/services/announcement_service.py 的 can_manage()、app/services/announcement_service.py 的 withdraw()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 A-33 修改公告（管理員）、F-03 修改公告｜程式（送出動作）
def _withdraw(announcement_id):
    user = _manager()
    ep = _ep(user)
    announcement = _announcement_or_404(announcement_id, user)
    try:
        service.withdraw(announcement, user)
    except ValueError as exc:
        once_message.put(str(exc), "error")
        return redirect(url_for(ep["list"]))
    once_message.put(f"已下架「{announcement.title}」")
    return redirect(url_for(ep["list"]))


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
