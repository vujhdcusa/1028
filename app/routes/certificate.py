"""科辦電子獎狀：學生申請 → 科辦編輯內文、核准或退回 → 產出獎狀與驗證頁。規則見 services/certificate_service.py。"""
import re

# 【這個檔案有哪些功能】報告時在 Antigravity 按 Ctrl+Shift+F 搜尋編號（例如 S-06）就能找到畫面、程式、資料表三層。
#   C-08 科章圖片（/certificates/seal.png）
#   C-09 看電子證明書（/certificates/<int:cert_id>）
#   C-10 公開的驗證頁（/verify）
#   F-04 查看電子獎狀（/staff/certificates）
#   F-05 科辦直接開立（/staff/certificates/new）
#   F-06 證明書範本（/staff/certificate-templates）
#   F-07 科辦批量開立（/staff/certificates/batch）
#   F-08 整批列印電子獎狀（/staff/certificates/print）
#   F-09 電子證明書明細（/staff/certificates/<int:cert_id>）
#   F-10 核准前對照獎懲原始檔（/staff/certificates/<int:cert_id>/source）
# 每個函式上方都有「┌ … 現場要改的話」說明：先看那段，再照著改。

from datetime import date, datetime, timezone

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for

from app.extensions import db
from app.models import AwardCertificate, Notification, Portfolio
from app.routes.main import get_current_user, role_required
from app.services import certificate_service as service
from app.services import award_source, input_guard
from app.services.file_preview import inline_file, preview_kind
from app.services.teacher_scope import can_view_student

certificate_bp = Blueprint("certificate", __name__)

# 12-02 夜間走查：證明文字上限（和畫面 maxlength 一致）。內文是 TEXT，依防呆報告建議 1000 字。
BODY_MAX = 1000
EVENT_MAX = 60
COURSE_MAX = 30
RETURN_REASON_MAX = 500     # award_certificates.return_reason 是 VARCHAR(500)


@certificate_bp.before_request
def closed_when_hidden():
    """管理員在「功能開關」隱藏電子獎狀時，直接打網址也只看到「此功能目前未開放」（2026-11-25）。
    公開驗證頁 /verify 例外：已印出的獎狀上有驗證網址，隱藏期間仍要能查驗。"""
    from app.services import e_certificate_switch, feature_switches
    if request.endpoint != "certificate.verify" and not e_certificate_switch.is_enabled():
        return feature_switches.closed_response("e_certificate")
    return None


@certificate_bp.app_template_global()
def certificate_layout(cert):
    """證明書頁用：學校格式證明書的各欄（標題、字號、內文、日期、要不要蓋章）。規則見 services/certificate_layout.py。"""
    from app.services import certificate_layout as layout
    return layout.fields(cert)


# ┌ 科章圖片
# │ 這是什麼：跟著主功能走的附屬網址（下載、授權回來、進度查詢或看原檔）；科章圖片（只放 instance/，不進版本控制；2026-11-30 使用者確認專題可使用科章）。沒有上傳就 404，證明書上不蓋章。
# │ 網址：GET /certificates/seal.png
# │ 誰能用：學生、導師、科辦教職員、系統管理員（看上面的 @role_required）
# │ 主要規則在：app/services/seal_image.py 的 has_seal()、app/services/seal_image.py 的 seal_path()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 C-08 科章圖片｜程式
@certificate_bp.get("/certificates/seal.png")
@role_required("student", "teacher", "staff", "admin")
def seal_image():
    """科章圖片（只放 instance/，不進版本控制；2026-11-30 使用者確認專題可使用科章）。沒有上傳就 404，證明書上不蓋章。"""
    from flask import send_file
    from app.services import seal_image as seal
    if not seal.has_seal():
        # 找不到這筆資料，顯示「找不到」（404）
        abort(404)
    # 把檔案傳給使用者下載或顯示；download_name= 後面是下載時的檔名
    return send_file(seal.seal_path(), mimetype="image/png", max_age=300)


@certificate_bp.app_template_global()
def certificate_kind_label(kind):
    """清單上的類別名稱（內建與主任新增的範本、舊的科學會與活動證明）。"""
    from app.services import certificate_templates
    return certificate_templates.kind_label(kind)


@certificate_bp.app_template_global()
def certificate_kinds(record):
    """學生經歷頁用：這筆紀錄可以申請哪幾種電子獎狀（[(kind, 標題, 說明), ...]）。"""
    return [(kind, service.KINDS[kind], service.KIND_HINTS[kind]) for kind in service.eligible_kinds(record)]


@certificate_bp.app_template_global()
def certificate_club_reminder(record):
    """學生經歷頁用：寫到科學會、社團的紀錄，提醒到學務處辦證明（科辦不開科學會證明）。"""
    return service.club_reminder(record)


# ┌ 送出動作：按下「套用」類按鈕後的處理（屬於「查看電子獎狀」頁面上的按鈕或表單；函式名 certificate_apply）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /student/portfolio/<int:portfolio_id>/certificate
# │ 誰能用：學生（看上面的 @role_required）
# │ 讀寫的資料表：電子獎狀（AwardCertificate）、學習歷程成果（Portfolio）、學校獎懲紀錄（SchoolAwardRecord）、系統設定（SystemSetting）
# │ 主要規則在：app/services/certificate_service.py 的 default_body()、app/services/certificate_service.py 的 default_title()、app/services/certificate_service.py 的 eligible_kinds()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 F-04 查看電子獎狀｜程式（送出動作）
@certificate_bp.post("/student/portfolio/<int:portfolio_id>/certificate")
@role_required("student")
def certificate_apply(portfolio_id):
    user = get_current_user()
    record = db.session.get(Portfolio, portfolio_id)
    if not record or record.student_id != user.id or record.deleted_at:
        # 找不到這筆資料，顯示「找不到」（404）
        abort(404)
    kinds = service.eligible_kinds(record)
    kind = request.form.get("kind") or (kinds[0] if kinds else "")
    if kind not in kinds:
        return ("只有從學校獎懲記錄匯入的紀錄可以申請電子獎狀：服務學習可申請服務證明，"
                "事由寫到 TA、助教可申請 TA 證明。科學會（社團）證明請到學務處辦理。"), 400
    cert = record.certificate
    if cert and cert.status in ("pending", "approved"):
        # 處理完跳到「修改經歷」（S-38）
        return redirect(url_for("student.portfolio_edit", portfolio_id=record.id))
    body = service.default_body(record, kind)  # 先算好內文，再加進 session，避免查詢時先存進一筆空白的
    if not cert:
        cert = AwardCertificate(portfolio=record)
    cert.status = "pending"
    cert.kind = kind
    cert.title = service.default_title(kind)
    cert.issuer = service.DEFAULT_ISSUER
    cert.body = body
    cert.return_reason = None
    db.session.add(cert)
    # 到這一行才真的存進資料庫（前面都只是準備）
    db.session.commit()
    # 處理完跳到「修改經歷」（S-38）
    return redirect(url_for("student.portfolio_edit", portfolio_id=record.id))


def _cert_or_404(cert_id):
    cert = db.session.get(AwardCertificate, cert_id)
    if not cert:
        abort(404)
    return cert


# ┌ 查看電子獎狀
# │ 這是什麼：使用者打開就會看到的頁面
# │ 網址：GET /staff/certificates
# │ 誰能用：科辦教職員（看上面的 @role_required）
# │ 畫面檔：app/templates/staff_certificates.html
# │ 讀寫的資料表：電子獎狀（AwardCertificate）
# │ 主要規則在：app/services/certificate_service.py 的 can_approve()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/staff_certificates.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 F-04 查看電子獎狀｜程式
@certificate_bp.get("/staff/certificates")
@role_required("staff")
def staff_list():
    pending = AwardCertificate.query.filter_by(status="pending").order_by(AwardCertificate.created_at).all()
    done = (AwardCertificate.query.filter(AwardCertificate.status != "pending")
            .order_by(AwardCertificate.reviewed_at.desc()).limit(20).all())
    # 顯示畫面：app/templates/staff_certificates.html
    return render_template("staff_certificates.html", user=get_current_user(), pending=pending, done=done,
                           can_approve=service.can_approve(get_current_user()))


# ┌ 科辦直接開立
# │ 這是什麼：使用者打開就會看到的頁面；科辦直接開立：選學生、類別、事由（TA 填課名），主任、副主任送出就核准並轉到獎狀頁；科助送出是待核准。
# │ 網址：POST /staff/certificates/new；GET /staff/certificates/new
# │ 誰能用：科辦教職員（看上面的 @role_required）
# │ 畫面檔：app/templates/staff_certificate_issue.html
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、電子獎狀（AwardCertificate）、通知（Notification）、學習歷程成果（Portfolio）、成果佐證（PortfolioEvidence）、學生基本資料（StudentProfile）、系統設定（SystemSetting）、使用者帳號（User）
# │ 主要規則在：app/services/audit_service.py 的 record()、app/services/certificate_layout.py 的 save_as_evidence_safely()、app/services/certificate_service.py 的 can_approve()、app/services/certificate_service.py 的 roc_year()、app/services/certificate_service.py 的 staff_issue()、app/services/certificate_templates.py 的 issue_choices()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/staff_certificate_issue.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# ┌ 開立頁的「自動帶入內文」（12-03 使用者：上面選好之後自動填入內容）
# │ 網址：GET /staff/certificates/new/preview（畫面上的小程式在欄位改變時呼叫，回傳 JSON，不存任何資料）
# │ 主要規則在：app/services/certificate_service.py 的 preview_text()（和真的開立用同一條規則）
# │ 現場要改的話：改內文句子 → 到「證明書範本」頁改；改「缺什麼就先不帶」的條件 → 改 preview_text()
# 功能 F-05 科辦直接開立｜程式
@certificate_bp.get("/staff/certificates/new/preview")
@role_required("staff")
def staff_issue_preview():
    from flask import jsonify
    from app.models import StudentProfile
    args = request.args
    student_no = args.get("student_no", "").strip()
    profile = StudentProfile.query.filter_by(student_no=student_no).first() if student_no else None
    student = profile.user if profile and profile.user and profile.user.role == "student" and profile.user.is_active else None
    year = args.get("school_year", "").strip()
    semester = args.get("semester", "").strip()
    body, missing = service.preview_text(
        student, args.get("kind", ""), args.get("event", ""),
        int(year) if year.isascii() and year.isdecimal() and 90 <= int(year) <= 200 else None,
        int(semester) if semester in ("1", "2") else None, args.get("course", ""))
    return jsonify(body=body, missing=missing)


# 功能 F-05 科辦直接開立｜程式
@certificate_bp.get("/staff/certificates/new")
@certificate_bp.post("/staff/certificates/new")
@role_required("staff")
def staff_issue():
    """科辦直接開立：選學生、類別、事由（TA 填課名），主任、副主任送出就核准並轉到獎狀頁；科助送出是待核准。"""
    from app.models import StudentProfile, User
    from app.services import audit_service
    user = get_current_user()
    students = (User.query.join(StudentProfile, StudentProfile.user_id == User.id)
                .filter(User.role == "student", User.is_active.is_(True))
                .order_by(StudentProfile.student_no).all())
    form = request.form if request.method == "POST" else {}
    this_year = service.roc_year(date.today())

    def render(error=None, status=200):
        from app.services import certificate_templates
        return render_template("staff_certificate_issue.html", user=user, students=students, form=form,
                               this_year=this_year, error=error, kinds=certificate_templates.issue_choices(),
                               can_approve=service.can_approve(user),
                               can_edit_templates=_can_edit_templates(user)), status

    if request.method == "GET":
        return render()
    student_no = form.get("student_no", "").strip()
    profile = StudentProfile.query.filter_by(student_no=student_no).first() if student_no else None
    if not profile or not profile.user or profile.user.role != "student":
        return render("找不到這個學號的學生，請從清單選擇。", 400)
    year = form.get("school_year", "").strip()
    semester = form.get("semester", "").strip()
    if year and not (year.isdecimal() and 90 <= int(year) <= 200):
        # 12-01 防呆：以前只檢查是數字，超大數字會讓資料庫溢位當掉
        return render("學年度請填民國年，例如 114。", 400)
    if semester and semester not in ("1", "2"):  # 12-02 夜間走查（S1-09）：學期 3、-1 以前默默變空白
        return render("學期只能選上學期或下學期。", 400)
    for field, limit, label in (("event", EVENT_MAX, "職務或事由"), ("course", COURSE_MAX, "課名"), ("body", BODY_MAX, "證明內文")):
        text = (form.get(field) or "").strip()
        if len(text) > limit:  # 12-02 夜間走查（S1-09、S2-06）：以前默默截斷或照存
            return render(f"{label}最多 {limit} 個字，現在是 {len(text)} 個字。", 400)
    try:
        cert = service.staff_issue(
            user, profile.user, form.get("kind", ""), form.get("event"),
            int(year) if year.isdigit() else None, int(semester) if semester in ("1", "2") else None,
            course=form.get("course"), body=form.get("body"))
    except ValueError as error:
        db.session.rollback()
        return render(str(error), 400)
    if cert.status == "approved":
        _notify_student(cert)
    audit_service.record(user, "certificate.issue", "award_certificate", cert.id,
                         f"{profile.student_no} {cert.title}")
    # 到這一行才真的存進資料庫（前面都只是準備）
    db.session.commit()
    if cert.status != "approved":
        # 畫面上方跳出的提示訊息：要改字就改引號裡的中文
        flash(f"已建立「{cert.title}」，等主任或副主任核准後才會給學生。")
        # 處理完跳到「查看電子獎狀」（F-04）
        return redirect(url_for("certificate.staff_list"))
    # 處理完跳到「看電子證明書」（C-09）
    return redirect(url_for("certificate.certificate_view", cert_id=cert.id))


def _can_edit_templates(user):
    """證明書範本只給主任、副主任與系統管理員改（2026-11-30）。"""
    return bool(user) and (user.role == "admin" or service.can_approve(user))


# ┌ 證明書範本
# │ 這是什麼：使用者打開就會看到的頁面；證明書範本：每一種分類的標題、內文句型、結語；可新增分類、停用新增的分類。改了只影響之後新開的證明書。
# │ 網址：POST /staff/certificate-templates；GET /staff/certificate-templates
# │ 誰能用：科辦教職員、系統管理員（看上面的 @role_required）
# │ 畫面檔：app/templates/staff_certificate_templates.html
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、系統設定（SystemSetting）
# │ 主要規則在：app/services/certificate_service.py 的 can_approve()、app/services/certificate_templates.py 的 all_templates()、app/services/certificate_templates.py 的 create()、app/services/certificate_templates.py 的 save()、app/services/certificate_templates.py 的 set_active()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/staff_certificate_templates.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 F-06 證明書範本｜程式
@certificate_bp.get("/staff/certificate-templates")
@certificate_bp.post("/staff/certificate-templates")
@role_required("staff", "admin")
def template_list():
    """證明書範本：每一種分類的標題、內文句型、結語；可新增分類、停用新增的分類。改了只影響之後新開的證明書。"""
    from app.services import certificate_templates as templates
    user = get_current_user()
    if not _can_edit_templates(user):
        # 沒有權限就擋下來，顯示「沒有權限」（403）
        abort(403)
    error, saved, status = None, request.args.get("saved"), 200
    if request.method == "POST":
        action = request.form.get("action")
        code = request.form.get("code", "")
        try:
            if action == "save":
                templates.save(code, request.form, user)
            elif action == "create":
                code = templates.create(request.form, user)
            elif action in ("disable", "enable"):
                templates.set_active(code, action == "enable", user)
            else:
                # 送來的資料格式不對，顯示錯誤（400）
                abort(400)
        except templates.TemplateError as exc:
            db.session.rollback()
            error, status = (code, str(exc)), 400
        else:
            # 到這一行才真的存進資料庫（前面都只是準備）
            db.session.commit()
            return redirect(url_for("certificate.template_list", saved=code) + f"#tpl-{code}")
    return render_template("staff_certificate_templates.html", user=user, items=templates.all_templates(),
                           placeholders=templates.PLACEHOLDERS, limits=templates.LIMITS, error=error,
                           saved=saved, form=request.form if request.method == "POST" else {}), status


# ┌ 科辦批量開立
# │ 這是什麼：使用者打開就會看到的頁面；科辦批量開立：貼上或上傳名單 → 預覽（含錯誤列）→ 確認後一次建立。規則見 services/certificate_batch_service.py。
# │ 網址：POST /staff/certificates/batch；GET /staff/certificates/batch
# │ 誰能用：科辦教職員（看上面的 @role_required）
# │ 畫面檔：app/templates/staff_certificate_batch.html
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、電子獎狀（AwardCertificate）、通知（Notification）、學習歷程成果（Portfolio）、成果佐證（PortfolioEvidence）、學生基本資料（StudentProfile）、系統設定（SystemSetting）、使用者帳號（User）
# │ 主要規則在：app/services/audit_service.py 的 record()、app/services/certificate_batch_service.py 的 decode_upload()、app/services/certificate_batch_service.py 的 issue_rows()、app/services/certificate_batch_service.py 的 parse_rows()、app/services/certificate_layout.py 的 save_as_evidence_safely()、app/services/certificate_service.py 的 can_approve()……
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/staff_certificate_batch.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 F-07 科辦批量開立｜程式
@certificate_bp.get("/staff/certificates/batch")
@certificate_bp.post("/staff/certificates/batch")
@role_required("staff")
def staff_batch():
    """科辦批量開立：貼上或上傳名單 → 預覽（含錯誤列）→ 確認後一次建立。規則見 services/certificate_batch_service.py。"""
    from app.services import audit_service
    from app.services import certificate_batch_service as batch
    user = get_current_user()
    default_title = service.KINDS[batch.KIND]

    from app.services import certificate_templates
    kind = request.form.get("kind") or batch.KIND  # 11-30：可選證明書範本的種類；不選就是活動證明

    def render(status=200, **context):
        context.setdefault("text", "")
        context.setdefault("title", default_title)
        return render_template("staff_certificate_batch.html", user=user, sample=batch.SAMPLE,
                               max_rows=batch.MAX_ROWS, kinds=certificate_templates.issue_choices(),
                               kind=kind, activity_kind=batch.KIND, **context), status

    if request.method == "GET":
        return render()
    text = request.form.get("rows", "")
    title = request.form.get("title", "").strip()[:50] or default_title
    uploaded = request.files.get("file")
    try:
        if uploaded and uploaded.filename:
            text = batch.decode_upload(uploaded.read(1024 * 1024 + 1)[:1024 * 1024])
        rows = batch.parse_rows(text, kind=kind)
    except batch.BatchRejected as error:
        return render(400, error=str(error), text=text, title=title)
    good = [row for row in rows if row.ok]
    bad = [row for row in rows if not row.ok]
    if request.form.get("action") != "confirm":
        return render(rows=rows, good=good, bad=bad, text=text, title=title)
    if not good:
        return render(400, rows=rows, good=good, bad=bad, text=text, title=title,
                      error="名單裡沒有可以建立的列，請修正後再試。")
    certs = batch.issue_rows(user, rows, title, kind=kind)
    for cert in certs:
        if cert.status == "approved":
            _notify_student(cert)
        audit_service.record(user, "certificate.issue", "award_certificate", cert.id)
    audit_service.record(user, "certificate.batch_issue", detail={"count": len(certs), "skipped": len(bad)})
    # 到這一行才真的存進資料庫（前面都只是準備）
    db.session.commit()
    return render(created=certs, bad=bad, title=title, approved=service.can_approve(user),
                  print_ids=",".join(str(cert.id) for cert in certs if cert.status == "approved"))


# ┌ 送出動作：主任、副主任一次核准勾選的待核准獎狀（科助批量建立後常常一次幾十張）。（屬於「科辦直接開立」頁面上的按鈕或表單；函式名 staff_approve_selected）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /staff/certificates/approve
# │ 誰能用：科辦教職員（看上面的 @role_required）
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、電子獎狀（AwardCertificate）、通知（Notification）、成果佐證（PortfolioEvidence）、使用者帳號（User）
# │ 主要規則在：app/services/audit_service.py 的 record()、app/services/certificate_layout.py 的 save_as_evidence_safely()、app/services/certificate_service.py 的 can_approve()、app/services/certificate_service.py 的 new_verify_code()、app/services/input_guard.py 的 id_list()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 F-05 科辦直接開立｜程式（送出動作）
@certificate_bp.post("/staff/certificates/approve")
@role_required("staff")
def staff_approve_selected():
    """主任、副主任一次核准勾選的待核准獎狀（科助批量建立後常常一次幾十張）。"""
    from app.services import audit_service
    user = get_current_user()
    if not service.can_approve(user):
        # 沒有權限就擋下來，顯示「沒有權限」（403）
        abort(403)
    ids = input_guard.id_list(request.form.getlist("ids"))  # 12-01 防呆：超大數字不再讓查詢當掉
    certs = (AwardCertificate.query.filter(AwardCertificate.id.in_(ids), AwardCertificate.status == "pending").all()
             if ids else [])
    now = datetime.now(timezone.utc)
    for cert in certs:
        cert.status, cert.return_reason, cert.issued_on = "approved", None, date.today()
        cert.verify_code = cert.verify_code or service.new_verify_code()
        cert.reviewed_by_id, cert.reviewed_at = user.id, now
        _notify_student(cert)
        audit_service.record(user, "certificate.approve", "award_certificate", cert.id)
    # 到這一行才真的存進資料庫（前面都只是準備）
    db.session.commit()
    # 畫面上方跳出的提示訊息：要改字就改引號裡的中文
    flash(f"已核准 {len(certs)} 張電子獎狀，學生已收到通知。" if certs else "沒有勾選待核准的獎狀。", "message" if certs else "warning")
    # 處理完跳到「查看電子獎狀」（F-04）
    return redirect(url_for("certificate.staff_list"))


# ┌ 整批列印電子獎狀
# │ 這是什麼：使用者打開就會看到的頁面；整批列印：一次開啟多張已核准的獎狀，一張一頁。
# │ 網址：GET /staff/certificates/print
# │ 誰能用：科辦教職員（看上面的 @role_required）
# │ 畫面檔：app/templates/certificate.html
# │ 讀寫的資料表：電子獎狀（AwardCertificate）
# │ 主要規則在：app/services/input_guard.py 的 id_list()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/certificate.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 F-08 整批列印電子獎狀｜程式
@certificate_bp.get("/staff/certificates/print")
@role_required("staff")
def staff_print():
    """整批列印：一次開啟多張已核准的獎狀，一張一頁。"""
    raw = request.args.get("ids", "")
    ids = input_guard.id_list(raw.split(","))  # 12-01 防呆：超大數字不再讓查詢當掉
    certs = (AwardCertificate.query.filter(AwardCertificate.id.in_(ids), AwardCertificate.status == "approved")
             .order_by(AwardCertificate.id).all()) if ids else []
    if not certs:
        # 找不到這筆資料，顯示「找不到」（404）
        abort(404)
    # 顯示畫面：app/templates/certificate.html
    return render_template("certificate.html", cert=certs[0], certs=certs, roc_date=service.roc_date,
                           today=date.today(), verify_url=url_for("certificate.verify", _external=True))


# 同一個審核頁分流儲存、核准與退回；後端依職稱限制核准。
# ┌ 電子證明書明細
# │ 這是什麼：使用者打開就會看到的頁面
# │ 網址：POST /staff/certificates/<int:cert_id>；GET /staff/certificates/<int:cert_id>
# │ 誰能用：科辦教職員（看上面的 @role_required）
# │ 畫面檔：app/templates/staff_certificate_review.html
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、電子獎狀（AwardCertificate）、通知（Notification）、成果佐證（PortfolioEvidence）、學校獎懲紀錄（SchoolAwardRecord）、使用者帳號（User）
# │ 主要規則在：app/services/audit_service.py 的 record()、app/services/certificate_layout.py 的 save_as_evidence_safely()、app/services/certificate_service.py 的 award_row()、app/services/certificate_service.py 的 can_approve()、app/services/certificate_service.py 的 new_verify_code()、app/services/file_preview.py 的 preview_kind()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/staff_certificate_review.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 F-09 電子證明書明細｜程式
@certificate_bp.get("/staff/certificates/<int:cert_id>")
@certificate_bp.post("/staff/certificates/<int:cert_id>")
@role_required("staff")
def staff_review(cert_id):
    user = get_current_user()
    cert = _cert_or_404(cert_id)
    if request.method == "GET":
        return _render_review(user, cert)

    if cert.status != "pending":
        return _render_review(user, cert, error="這筆申請已處理，不能重複審核。"), 409

    action = request.form.get("action")
    if action not in ("save", "return", "approve"):
        return _render_review(user, cert, error="不認得這個動作，請用頁面上的「儲存」「核准」或「退回」按鈕。"), 400
    # 12-02 夜間走查（S1-08、S2-05、S2-06）：以前標題、內文全空白時沒改卻顯示「已儲存」，內文 20000 字照存，
    # 標題超過 50 字默默截斷。現在空白或超過上限就說明原因、留在審核頁，不改資料。
    for field, limit, label in (("title", AwardCertificate.title.type.length, "標題"),
                                ("issuer", AwardCertificate.issuer.type.length, "發證單位"),
                                ("body", BODY_MAX, "內文")):
        if field not in request.form:
            continue
        text = request.form.get(field, "").strip()
        if action != "return" and not text:
            return _render_review(user, cert, error=f"{label}不能空白。"), 400
        if len(text) > limit:
            return _render_review(user, cert, error=f"{label}最多 {limit} 個字，現在是 {len(text)} 個字。"), 400
    cert.title = request.form.get("title", cert.title).strip() or cert.title
    cert.issuer = request.form.get("issuer", cert.issuer).strip() or cert.issuer
    cert.body = request.form.get("body", cert.body).strip() or cert.body
    if action == "save":
        # 科助核對、修改完內文先存起來，留給主任或副主任核准（不改狀態、不通知學生）
        from app.services import audit_service
        audit_service.record(user, "certificate.edit", "award_certificate", cert.id)
        db.session.commit()
        # 畫面上方跳出的提示訊息：要改字就改引號裡的中文
        flash(f"已儲存「{cert.title}」的修改，等主任或副主任核准。")
        # 處理完跳到「查看電子獎狀」（F-04）
        return redirect(url_for("certificate.staff_list"))
    if action == "return":
        reason = request.form.get("return_reason", "").strip()
        if not reason:
            return _render_review(user, cert, error="退回時請寫原因，學生才知道要補什麼。"), 400
        if len(reason) > RETURN_REASON_MAX:
            return _render_review(user, cert, error=f"退回原因最多 {RETURN_REASON_MAX} 個字，現在是 {len(reason)} 個字。"), 400
        cert.status, cert.return_reason = "returned", reason
    elif action == "approve":
        if not service.can_approve(user):
            return _render_review(user, cert, error="核准電子獎狀要由主任或副主任按；你可以先修改內文，請主任或副主任核准。"), 403
        cert.status, cert.return_reason = "approved", None
        cert.issued_on = date.today()
        cert.verify_code = cert.verify_code or service.new_verify_code()
    cert.reviewed_by_id, cert.reviewed_at = user.id, datetime.now(timezone.utc)
    _notify_student(cert)
    from app.services import audit_service
    audit_service.record(user, "certificate.approve" if action == "approve" else "certificate.return",
                         "award_certificate", cert.id)
    # 到這一行才真的存進資料庫（前面都只是準備）
    db.session.commit()
    # 處理完跳到「查看電子獎狀」（F-04）
    return redirect(url_for("certificate.staff_list"))


def _render_review(user, cert, error=None):
    """審核頁：直接附上獎懲記錄原文與學生上傳的原始檔，科助不必離開頁面就能對照。"""
    document = cert.portfolio.source_document
    return render_template(
        "staff_certificate_review.html", user=user, cert=cert, error=error, can_approve=service.can_approve(user),
        award_row=service.award_row(cert.portfolio), kind_label=certificate_kind_label(cert.kind),
        source_kind=preview_kind(document.display_name) if document else None,
        source_info=award_source.for_portfolios([cert.portfolio]).get(cert.portfolio.id),
    )


def _notify_student(cert):
    """核准或退回時寄站內通知給學生：核准連到獎狀，退回連到修改頁。"""
    if cert.status == "approved":
        # 11-30：核准時把學校格式證明書畫成圖片，存成這筆經歷的佐證（我的檔案、獎狀頁、備審打包、實習履歷都會帶到）
        from app.services import certificate_layout
        certificate_layout.save_as_evidence_safely(cert)
        verb = "開立" if cert.portfolio.source == "department_certificate" else "核准"
        message = f"科辦已{verb}你的電子獎狀「{cert.title}」，可以查看與列印。"
        link = url_for("certificate.certificate_view", cert_id=cert.id)
    else:
        message = f"科辦退回你的電子獎狀申請「{cert.title}」：{cert.return_reason}"
        link = url_for("student.portfolio_edit", portfolio_id=cert.portfolio_id)
    if len(message) > 255:
        message = message[:254] + "…"
    db.session.add(Notification(recipient_id=cert.student_id, message=message, link=link))


# ┌ 核准前對照獎懲原始檔
# │ 這是什麼：跟著主功能走的附屬網址（下載、授權回來、進度查詢或看原檔）；科辦核准前對照學生上傳的獎懲記錄原始檔。
# │ 網址：GET /staff/certificates/<int:cert_id>/source
# │ 誰能用：科辦教職員（看上面的 @role_required）
# │ 讀寫的資料表：電子獎狀（AwardCertificate）、使用者帳號（User）
# │ 主要規則在：app/services/file_preview.py 的 inline_file()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 F-10 核准前對照獎懲原始檔｜程式
@certificate_bp.get("/staff/certificates/<int:cert_id>/source")
@role_required("staff")
def staff_source(cert_id):
    """科辦核准前對照學生上傳的獎懲記錄原始檔。"""
    document = _cert_or_404(cert_id).portfolio.source_document
    if not document:
        # 找不到這筆資料，顯示「找不到」（404）
        abort(404)
    return inline_file(document.file_path, document.display_name)


# ┌ 看電子證明書
# │ 這是什麼：使用者打開就會看到的頁面
# │ 網址：GET /certificates/<int:cert_id>
# │ 誰能用：學生、導師、科辦教職員、系統管理員（看上面的 @role_required）
# │ 畫面檔：app/templates/certificate.html
# │ 讀寫的資料表：電子獎狀（AwardCertificate）、導師班級關係（ClassAdvisor）、學生基本資料（StudentProfile）、使用者帳號（User）、使用者身分組（UserIdentity）
# │ 主要規則在：app/services/teacher_scope.py 的 can_view_student()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/certificate.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 C-09 看電子證明書｜程式
@certificate_bp.get("/certificates/<int:cert_id>")
@role_required("student", "teacher", "staff", "admin")
def certificate_view(cert_id):
    user = get_current_user()
    cert = _cert_or_404(cert_id)
    allowed = (user.role in ("staff", "admin") or user.id == cert.student_id
               or (user.role == "teacher" and can_view_student(user, cert.student)))
    if not allowed:
        # 沒有權限就擋下來，顯示「沒有權限」（403）
        abort(403)
    if cert.status != "approved" and user.role not in ("staff", "admin"):
        # 找不到這筆資料，顯示「找不到」（404）
        abort(404)
    # 顯示畫面：app/templates/certificate.html
    return render_template("certificate.html", cert=cert, certs=[cert], roc_date=service.roc_date,
                           today=date.today(), verify_url=url_for("certificate.verify", _external=True))


# ┌ 公開的驗證頁
# │ 這是什麼：使用者打開就會看到的頁面；公開的驗證頁：輸入驗證碼，確認獎狀是否由本系統核發。不顯示學號，姓名遮蔽。
# │ 網址：GET /verify
# │ 畫面檔：app/templates/certificate_verify.html
# │ 讀寫的資料表：電子獎狀（AwardCertificate）
# │ 主要規則在：app/services/certificate_service.py 的 mask_name()、app/services/certificate_service.py 的 roc_date()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/certificate_verify.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 C-10 公開的驗證頁｜程式
@certificate_bp.get("/verify")
def verify():
    """公開的驗證頁：輸入驗證碼，確認獎狀是否由本系統核發。不顯示學號，姓名遮蔽。"""
    code = request.args.get("code", "").strip().upper()
    from app.services import ascii_fields  # 12-02：驗證碼只會是英數字，打中文直接說明，不去查
    code_error = ascii_fields.problem("code", code, "驗證碼")
    # 12-02 另一邊的防呆：驗證碼是 8 個英文字母和數字；格式不對直接說明，不用查
    bad_format = bool(code) and not code_error and not re.fullmatch(r"[A-Z0-9]{8}", code)
    cert = AwardCertificate.query.filter_by(verify_code=code, status="approved").first() if code and not code_error and not bad_format else None
    # 顯示畫面：app/templates/certificate_verify.html
    return render_template("certificate_verify.html", code=code, cert=cert, code_error=code_error, bad_format=bad_format,
                           masked_name=service.mask_name(cert.student.display_name) if cert else "",
                           issued=service.roc_date(cert.issued_on) if cert else "")
