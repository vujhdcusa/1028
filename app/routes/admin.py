
# 【這個檔案有哪些功能】報告時在 Antigravity 按 Ctrl+Shift+F 搜尋編號（例如 S-06）就能找到畫面、程式、資料表三層。
#   A-01 課程規則（/admin/course-rules）
#   A-02 排行篩選選項（/admin/match-filters）
#   A-03 帳號管理（/admin/accounts）
#   A-04 Google 登入設定（/admin/google-workspace）
#   A-05 送審檢查清單（/admin/project-types）
#   A-06 二技升學校系（/admin/programs）
#   A-07 升學管道與簡章 Agent（/admin/agent）
#   A-08 資管科最新活動 Agent（/admin/im-news）
#   A-09 修業科目表（/admin/curriculum）
#   A-10 導師班級（/admin/classes）
#   A-11 AI 設定（/admin/ai）
#   A-12 功能開關（/admin/feature-switches）
#   A-13 電子獎狀開關（/admin/e-certificate）
#   A-14 OCR 辨識設定（/admin/ocr）
#   A-15 改回全部角色（/admin/audit-logs）
# 每個函式上方都有「┌ … 現場要改的話」說明：先看那段，再照著改。
from datetime import date, datetime, timezone
from hashlib import sha256
import json
import re
from urllib.parse import urlparse

from flask import Blueprint, Response, abort, current_app, flash, jsonify, redirect, render_template, request, session, url_for

from app.extensions import db
from app.security import validate_upload_filename
from app.models import (
    AdmissionEligibilityRule,
    AdmissionProgram,
    AgentTask,
    AuditLog,
    PublicSource,
    PublicSourceChange,
    PublicSourceSnapshot,
    AdmissionRequirementItem,
    ClassAdvisor,
    CourseRule,
    MatchFilterOption,
    ProjectType,
    RequirementItem,
    RequirementTemplate,
    StudentProfile,
    User,
    DeveloperOverride,
)
from app.services import class_assignment_service
from app.services import admission_agent_service as agent
from app.services import audit_service, backup_email, email_notify, upkeep_values
from app.services import staff_accounts
from app.services.staff_accounts import STAFF_TITLES
from app.services import page_notice

CHIEF_TITLE = "主任"  # 帳號管理「主任」篩選鈕比對的職稱（STAFF_TITLES 的第一個）
from app.services import admission_score_reader
from app.services.admission_service import import_seed_programs, published_programs, refresh_seed_details
from app.services.admission_eligibility_service import validate_eligibility_condition
from app.services.ai_gateway import ready as ai_gateway_ready
from app.services import agent_scheduler
from app.services.gap_service import ALL_LABELS
from app.services.journey_service import academic_year_of
from app.models.match_filter import MATCH_FILTER_CATEGORIES
from app.routes.main import get_current_user, role_required


admin_bp = Blueprint("admin", __name__)


def _developer_target(path, selector):
    if not isinstance(path, str) or not path.startswith("/") or len(path) > 255 or "?" in path or "#" in path:
        raise ValueError("頁面路徑格式不正確。")
    if not isinstance(selector, str) or not selector.strip() or len(selector) > 500:
        raise ValueError("頁面元素選取器格式不正確。")
    if any(ch in selector for ch in "{};"):
        raise ValueError("頁面元素選取器含有不允許的字元。")
    return path, selector.strip()


@admin_bp.get("/api/developer-overrides")
def developer_overrides():
    """回傳目前頁面的已確認文字／顏色設定；不回傳個資或管理員資料。"""
    path = request.args.get("path", "")
    try:
        path, _ = _developer_target(path, "placeholder")
    except ValueError:
        return jsonify(error="頁面路徑格式不正確。"), 400
    rows = DeveloperOverride.query.filter_by(path=path, active=True).all()
    return jsonify(overrides=[{"selector": row.selector, "text": row.replacement_text,
                               "color": row.text_color} for row in rows])


@admin_bp.post("/admin/developer-overrides")
@role_required("admin")
def save_developer_override():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        data = request.form
    disabling = str(data.get("active", "1")).strip().lower() in {"0", "false", "no", "off"}
    try:
        path, selector = _developer_target(data.get("path"), data.get("selector"))
        if disabling:
            row = DeveloperOverride.query.filter_by(path=path, selector=selector).first()
            if row is None:
                return jsonify(error="找不到這個頁面的已儲存設定。"), 404
            row.active = False
            db.session.add(AuditLog(user_id=get_current_user().id, action="admin.developer_override.disable",
                                    target_type="developer_override", target_id=row.id,
                                    detail_json={"path": path, "selector": selector}))
            db.session.commit()
            return jsonify(ok=True, message="已停用；重新整理後會恢復原本內容。", selector=selector)
        text = data.get("text")
        color = data.get("color")
        if text is not None:
            text = str(text).strip()
            if not text or len(text) > 80:
                raise ValueError("修改文字不可為空白，且最多 80 字。")
        if color is not None:
            color = str(color).strip().lower()
            if not re.fullmatch(r"#[0-9a-f]{6}", color):
                raise ValueError("文字顏色格式不正確。")
        if text is None and color is None:
            raise ValueError("請輸入文字或選擇文字顏色。")
    except ValueError as exc:
        return jsonify(error=str(exc)), 400

    row = DeveloperOverride.query.filter_by(path=path, selector=selector).first()
    if row is None:
        row = DeveloperOverride(path=path, selector=selector, created_by_id=get_current_user().id)
        db.session.add(row)
    # 只改文字或只改顏色時，保留另一項已儲存的設定；已停用的設定重新儲存時從頭算
    keep = bool(row.active)
    row.replacement_text = text if text is not None or not keep else row.replacement_text
    row.text_color = color if color is not None or not keep else row.text_color
    row.active = True
    db.session.add(AuditLog(user_id=get_current_user().id, action="admin.developer_override.save",
                            target_type="developer_override", target_id=row.id,
                            detail_json={"path": path, "selector": selector, "has_text": text is not None,
                                         "has_color": color is not None}))
    db.session.commit()
    return jsonify(ok=True, message="已儲存；重新整理後會套用。", selector=selector)


@admin_bp.route("/admin/developer-preview", methods=["GET", "POST"])
@role_required("admin")
def developer_preview():
    from scripts.preview_developer_patch import ROOT, TEMPLATE, current_heading, preview_heading

    draft = request.form.get("heading", "").strip()
    preview = current = diff = fingerprint = error = None
    status = 200
    try:
        source = (ROOT / TEMPLATE).read_bytes()
        template = source.decode("utf-8").replace("\r\n", "\n")
        current = current_heading(template)
        if request.method == "POST":
            diff = preview_heading(template, draft)
            preview = draft
            fingerprint = sha256(source + b"\0" + diff.encode("utf-8")).hexdigest()
    except ValueError as exc:
        error = str(exc)
        status = 400
    except OSError:
        error = "目前無法讀取登入模板，請確認檔案是否存在。"
        status = 400
    if diff and request.form.get("action") == "download":
        if request.form.get("fingerprint") == fingerprint:
            return Response(diff, mimetype="text/plain", headers={
                "Content-Disposition": 'attachment; filename="login-heading.patch"',
                "Cache-Control": "no-store",
            })
        error = "預覽內容已變更，請重新檢查下方差異後再下載。"
        status = 409
    return render_template(
        "admin_developer_preview.html", user=get_current_user(), draft=draft[:80],
        preview=preview, current=current, diff=diff, fingerprint=fingerprint, error=error,
    ), status


@admin_bp.get("/admin/developer-workbench")
@role_required("admin")
def developer_workbench():
    return render_template("admin_developer_workbench.html", user=get_current_user(), examples=(
        ("學生", "我的學習歷程", "查看已確認的課程與升學目標。"),
        ("導師", "導師工作台", "整理班級進度與待確認項目。"),
        ("科辦", "科辦工作台", "查看科務與行政待辦。"),
        ("管理員", "系統總覽", "查看帳號與系統設定入口。"),
    ))

SORT_MAX = 999
REQUIREMENT_DESCRIPTION_MAX = 1000   # requirement_items.description 是 TEXT，12-02 夜間走查（S1-13）訂上限
REQUIREMENT_STAGES = ("midterm", "review_1", "review_2")   # 和畫面下拉選單相同


def _limit(text, column, label):
    """12-02 夜間走查（S1-12、S1-13）：文字超過資料表欄位長度時，以前展示站照存 5000 字。依欄位定義擋下。"""
    limit = column.type.length
    if text and len(text) > limit:
        abort(400, description=f"{label}最多 {limit} 個字，現在是 {len(text)} 個字。")


def _sort_order(raw):
    """12-02 夜間走查（S1-15）：排序 -1、999999999 都存。只收空白（當 0）或 0～999 的整數。"""
    text = (raw or "").strip()
    if not text:
        return 0
    if not text.isdigit() or int(text) > SORT_MAX:
        abort(400, description=f"排序只能填 0～{SORT_MAX} 的整數，現在是「{text[:20]}」。")
    return int(text)


def _normalise_course_name(value):
    return "".join(value.split())


# ┌ 課程規則
# │ 這是什麼：使用者打開就會看到的頁面
# │ 網址：GET、POST /admin/course-rules
# │ 誰能用：系統管理員（看上面的 @role_required）
# │ 畫面檔：app/templates/admin_course_rules.html
# │ 讀寫的資料表：課程與畢業規則（CourseRule）
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/admin_course_rules.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 A-01 課程規則｜程式
@admin_bp.route("/admin/course-rules", methods=["GET", "POST"])
@role_required("admin")
def course_rules():
    if request.method == "POST":
        course_name = request.form.get("course_name", "").strip()
        normalized_course_name = _normalise_course_name(course_name)
        category = request.form.get("category", "").strip()
        requirement_type = request.form.get("requirement_type", "").strip()
        try:
            school_year = int(request.form.get("school_year", ""))
            credits_value = request.form.get("credits", "").strip()
            credits = int(credits_value) if credits_value else None
        except ValueError:
            abort(400, description="學年度與學分要填數字。")
        # 12-01 防呆：以前學分可以填負數、學年度不限範圍（和成績單確認頁一樣，學分 0～99）
        if not 1 <= school_year <= 999 or (credits is not None and not 0 <= credits <= 99):
            # 送來的資料格式不對，顯示錯誤（400）
            abort(400, description="學年度要填 1～999，學分要填 0～99。")
        if not normalized_course_name or not category or requirement_type not in {"required", "elective"}:
            abort(400, description="課程名稱、分類與必選修都要填。")
        _limit(course_name, CourseRule.course_name, "課程名稱")
        _limit(category, CourseRule.category, "分類")
        _limit(request.form.get("ability_domain", "").strip(), CourseRule.ability_domain, "能力領域")
        if CourseRule.query.filter_by(
            school_year=school_year, normalized_course_name=normalized_course_name
        ).first():
            abort(400, description="這個學年度已經有同名課程的規則。")
        db.session.add(CourseRule(
            school_year=school_year,
            course_name=course_name,
            normalized_course_name=normalized_course_name,
            category=category,
            requirement_type=requirement_type,
            credits=credits,
            ability_domain=request.form.get("ability_domain", "").strip() or None,
            is_active=True,
        ))
        # 到這一行才真的存進資料庫（前面都只是準備）
        db.session.commit()
        # 處理完跳到「課程規則」（A-01）
        return redirect(url_for("admin.course_rules"))
    # 顯示畫面：app/templates/admin_course_rules.html
    return render_template(
        "admin_course_rules.html",
        user=get_current_user(),
        course_rules=CourseRule.query.order_by(CourseRule.school_year.desc(), CourseRule.course_name.asc()).all(),
    )


# ┌ 送出動作：按下「切換開關」類按鈕後的處理（屬於「課程規則」頁面上的按鈕或表單；函式名 toggle_course_rule_active）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /admin/course-rules/<int:rule_id>/toggle-active
# │ 誰能用：系統管理員（看上面的 @role_required）
# │ 讀寫的資料表：課程與畢業規則（CourseRule）
# │ 現場要改的話：
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 A-01 課程規則｜程式（送出動作）
@admin_bp.post("/admin/course-rules/<int:rule_id>/toggle-active")
@role_required("admin")
def toggle_course_rule_active(rule_id):
    rule = db.session.get(CourseRule, rule_id)
    if not rule:
        # 找不到這筆資料，顯示「找不到」（404）
        abort(404)
    rule.is_active = not rule.is_active
    # 到這一行才真的存進資料庫（前面都只是準備）
    db.session.commit()
    # 處理完跳到「課程規則」（A-01）
    return redirect(url_for("admin.course_rules"))


MATCH_FILTER_CATEGORY_LABELS = {"department": "科系", "region": "地區（尚未啟用）", "level": "學制", "eligible": "是否可報"}


MATCH_FILTER_ELIGIBLE_VALUES = {"eligible": "可報", "needs_check": "需確認", "ineligible": "不可報"}


def _check_match_filter_label(label):
    limit = MatchFilterOption.label.type.length
    if len(label) > limit:
        abort(400, description=f"顯示名稱不可超過 {limit} 個字")


# ┌ 排行篩選選項
# │ 這是什麼：使用者打開就會看到的頁面
# │ 網址：GET、POST /admin/match-filters
# │ 誰能用：系統管理員（看上面的 @role_required）
# │ 畫面檔：app/templates/admin_match_filters.html
# │ 讀寫的資料表：招生規則版本（AdmissionProgram）、校系篩選選項（MatchFilterOption）
# │ 主要規則在：app/services/admission_service.py 的 published_programs()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/admin_match_filters.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 A-02 排行篩選選項｜程式
@admin_bp.route("/admin/match-filters", methods=["GET", "POST"])
@role_required("admin")
def match_filters():
    if request.method == "POST":
        category = request.form.get("category", "").strip()
        label = request.form.get("label", "").strip()
        value = request.form.get("value", "").strip()
        sort_order = _sort_order(request.form.get("sort_order"))
        if category not in MATCH_FILTER_CATEGORIES or not label or not value:
            # 送來的資料格式不對，顯示錯誤（400）
            abort(400, description="類別、顯示名稱與值都要填。")
        _check_match_filter_label(label)
        if len(value) > MatchFilterOption.value.type.length:
            abort(400, description=f"值不可超過 {MatchFilterOption.value.type.length} 個字")
        if category == "eligible" and value not in MATCH_FILTER_ELIGIBLE_VALUES:
            abort(400, description="「是否可報」的值只能是 eligible、needs_check、ineligible")
        if MatchFilterOption.query.filter_by(category=category, value=value).first():
            abort(400, description="這個篩選選項已經存在。")
        db.session.add(MatchFilterOption(
            category=category, label=label, value=value, sort_order=sort_order, is_active=True,
        ))
        # 到這一行才真的存進資料庫（前面都只是準備）
        db.session.commit()
        # 處理完跳到「排行篩選選項」（A-02）
        return redirect(url_for("admin.match_filters"))
    # 顯示畫面：app/templates/admin_match_filters.html
    return render_template(
        "admin_match_filters.html",
        user=get_current_user(),
        options=MatchFilterOption.query.order_by(
            MatchFilterOption.category.asc(), MatchFilterOption.sort_order.asc(), MatchFilterOption.id.asc()
        ).all(),
        category_labels=MATCH_FILTER_CATEGORY_LABELS,
        eligible_values=MATCH_FILTER_ELIGIBLE_VALUES,
        level_values=sorted({p.admission_category for p in published_programs() if p.admission_category}),
    )


# ┌ 送出動作：按下「修改」類按鈕後的處理（屬於「排行篩選選項」頁面上的按鈕或表單；函式名 edit_match_filter）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /admin/match-filters/<int:option_id>/edit
# │ 誰能用：系統管理員（看上面的 @role_required）
# │ 讀寫的資料表：校系篩選選項（MatchFilterOption）
# │ 現場要改的話：
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 A-02 排行篩選選項｜程式（送出動作）
@admin_bp.post("/admin/match-filters/<int:option_id>/edit")
@role_required("admin")
def edit_match_filter(option_id):
    option = db.session.get(MatchFilterOption, option_id)
    if not option:
        # 找不到這筆資料，顯示「找不到」（404）
        abort(404)
    label = request.form.get("label", "").strip()
    if not label:
        # 送來的資料格式不對，顯示錯誤（400）
        abort(400, description="顯示名稱不可空白")
    _check_match_filter_label(label)
    sort_order = _sort_order(request.form.get("sort_order"))
    option.label = label
    option.sort_order = sort_order
    # 到這一行才真的存進資料庫（前面都只是準備）
    db.session.commit()
    # 處理完跳到「排行篩選選項」（A-02）
    return redirect(url_for("admin.match_filters"))


# ┌ 送出動作：按下「切換開關」類按鈕後的處理（屬於「排行篩選選項」頁面上的按鈕或表單；函式名 toggle_match_filter）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /admin/match-filters/<int:option_id>/toggle-active
# │ 誰能用：系統管理員（看上面的 @role_required）
# │ 讀寫的資料表：校系篩選選項（MatchFilterOption）
# │ 現場要改的話：
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 A-02 排行篩選選項｜程式（送出動作）
@admin_bp.post("/admin/match-filters/<int:option_id>/toggle-active")
@role_required("admin")
def toggle_match_filter(option_id):
    option = db.session.get(MatchFilterOption, option_id)
    if not option:
        # 找不到這筆資料，顯示「找不到」（404）
        abort(404)
    option.is_active = not option.is_active
    # 到這一行才真的存進資料庫（前面都只是準備）
    db.session.commit()
    # 處理完跳到「排行篩選選項」（A-02）
    return redirect(url_for("admin.match_filters"))


ACCOUNT_PAGE_SIZE = 20
NO_CLASS_FILTER = "__none__"  # 帳號管理班級下拉的「沒有班級」（12-03）；不會和真的班級名稱撞到


# 功能 A-03｜共用程式
def _account_search(q):
    """帳號管理搜尋框的條件。12-28 大測試 A-16：輸入 % 或 _ 會被資料庫當成「任何字」，結果列出全部帳號；
    這裡把它們當成一般文字（前面加跳脫字元），找不到就是 0 筆。"""
    from sqlalchemy import or_
    like = "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
    return or_(*(column.ilike(like, escape="\\") for column in (
        User.username, User.display_name, User.email, StudentProfile.student_no, StudentProfile.class_name)))


# ┌ 帳號管理
# │ 這是什麼：使用者打開就會看到的頁面
# │ 網址：GET /admin/accounts
# │ 誰能用：系統管理員（看上面的 @role_required）
# │ 畫面檔：app/templates/admin_accounts.html
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、學生基本資料（StudentProfile）、系統設定（SystemSetting）、使用者帳號（User）
# │ 主要規則在：app/services/backup_email.py 的 pending()、app/services/email_notify.py 的 smtp_ready()、app/services/filter_guard.py 的 class_grade_order()、app/services/filter_guard.py 的 reconcile()、app/services/google_workspace.py 的 settings()、app/services/journey_service.py 的 academic_year_of()……
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/admin_accounts.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 A-03 帳號管理｜程式
@admin_bp.get("/admin/accounts")
@role_required("admin")
def accounts():
    from app.services import login_guard
    from sqlalchemy import func, or_
    q = request.args.get("q", "").strip()[:50]
    role = request.args.get("role", "")
    uid = request.args.get("uid", type=int)  # 從操作紀錄點使用者編號過來，只列那一個帳號
    if role not in ("student", "teacher", "staff", "admin"):
        role = ""

    def _searched(query):
        if not q:
            return query
        return query.outerjoin(StudentProfile, StudentProfile.user_id == User.id).filter(_account_search(q))

    # 角色件數依搜尋文字計算，和清單同口徑
    role_counts = dict(_searched(db.session.query(User.role, func.count(User.id.distinct()))
                                 .select_from(User)).group_by(User.role).all())
    # 12-03 使用者：身分篩選多一顆「主任」（科辦裡職稱是主任的），件數同樣依搜尋文字計算
    chief_count = _searched(db.session.query(func.count(User.id.distinct())).select_from(User)).filter(
        User.role == "staff", User.job_title == CHIEF_TITLE).scalar() or 0
    # 12-02 篩選連動：選「科辦」可再選職稱、選「學生」可再選班級；選項只列搜尋結果裡真的有的（附筆數）。
    # 網址帶了不成立的組合（例如導師＋科助、科辦＋某班）就改回全部並說明，不無聲地顯示 0 筆。
    from app.services import filter_guard
    role_names = {"student": "學生", "teacher": "導師", "staff": "科辦", "admin": "管理員"}
    job_title = request.args.get("job_title", "").strip()[:30]
    class_name = request.args.get("class_name", "").strip()[:50]
    title_counts = dict(_searched(db.session.query(User.job_title, func.count(User.id.distinct())).select_from(User))
                        .filter(User.role == "staff", User.job_title.isnot(None), User.job_title != "")
                        .group_by(User.job_title).all()) if role == "staff" else {}
    class_counts = {}
    if role == "student":
        class_query = (db.session.query(StudentProfile.class_name, func.count(User.id.distinct()))
                       .select_from(User).join(StudentProfile, StudentProfile.user_id == User.id)
                       .filter(User.role == "student", StudentProfile.class_name.isnot(None), StudentProfile.class_name != ""))
        if q:
            class_query = class_query.filter(_account_search(q))
        class_counts = dict(class_query.group_by(StudentProfile.class_name).all())
    # 12-03 使用者：班級下拉多一項「沒有班級」，一次列出還沒排班的學生（Google 登入建立的帳號、延畢生），方便逐一填班級
    no_class_count = 0
    if role == "student":
        no_class_count = _searched(User.query).filter(
            User.role == "student",
            ~User.id.in_(db.session.query(StudentProfile.user_id).filter(
                StudentProfile.class_name.isnot(None), StudentProfile.class_name != ""))).count()
    parent_text = role_names.get(role, "全部身分") + (f"（搜尋「{q}」）" if q else "")
    class_allowed = set(class_counts) | ({NO_CLASS_FILTER} if role == "student" else set())
    for value, allowed, label in ((job_title, title_counts, "職稱"), (class_name, class_allowed, "班級")):
        _fixed, note = filter_guard.reconcile(value, set(allowed), label=label, parent_text=parent_text)
        if note:
            # 畫面上方跳出的提示訊息：要改字就改引號裡的中文
            flash(note, "warning")
    job_title = job_title if job_title in title_counts else ""
    class_name = class_name if class_name in class_allowed else ""
    listing = _searched(User.query)
    if uid:
        listing = listing.filter(User.id == uid)
    if role:
        listing = listing.filter(User.role == role)
    if job_title:
        listing = listing.filter(User.job_title == job_title)
    if class_name == NO_CLASS_FILTER:
        listing = listing.filter(User.role == "student", ~User.id.in_(
            db.session.query(StudentProfile.user_id).filter(
                StudentProfile.class_name.isnot(None), StudentProfile.class_name != "")))
    elif class_name:
        listing = listing.filter(User.id.in_(db.session.query(StudentProfile.user_id)
                                             .filter(StudentProfile.class_name == class_name)))
    total = listing.count()
    pages = max(1, -(-total // ACCOUNT_PAGE_SIZE))
    try:
        page = int(request.args.get("page", 1))
    except ValueError:
        page = 1
    page = min(max(page, 1), pages)
    # 2026-11-26 管理員走查：原本依英文角色代碼排序，變成「管理員、科辦、學生、老師」，老師被擠到最後；
    # 改成依身分高低固定順序：管理員、科辦、導師、學生
    from sqlalchemy import case
    role_order = case({"admin": 0, "staff": 1, "teacher": 2, "student": 3}, value=User.role, else_=9)
    page_accounts = (listing.order_by(role_order, User.username.asc())
                     .offset((page - 1) * ACCOUNT_PAGE_SIZE).limit(ACCOUNT_PAGE_SIZE).all())
    # 顯示畫面：app/templates/admin_accounts.html
    return render_template(
        "admin_accounts.html",
        user=get_current_user(),
        primary_admin_id=(staff_accounts.primary_admin().id if staff_accounts.primary_admin() else None),
        actor_is_primary=staff_accounts.is_primary_admin(get_current_user()),
        accounts=page_accounts,
        q=q, uid=uid, role=role, role_counts=role_counts, total=total, page=page, pages=pages,
        chief_count=chief_count, chief_title=CHIEF_TITLE,
        job_title=job_title, class_name=class_name, title_counts=title_counts, role_names=role_names,
        class_options=sorted(class_counts.items(), key=lambda item: filter_guard.class_grade_order(item[0])),
        no_class_filter=NO_CLASS_FILTER, no_class_count=no_class_count,
        page_offset=(page - 1) * ACCOUNT_PAGE_SIZE,
        admission_import=session.pop("admission_import", None),
        staff_result=session.pop("staff_account_result", None),
        staff_titles=STAFF_TITLES,
        staff_domain=_staff_domain(),
        locked_usernames=login_guard.locked_usernames(),
        backup_pending=backup_email.pending(),
        backup_result=session.pop("backup_email_result", None),
        reset_result=session.pop("password_reset_result", None),
        student_create=session.pop("student_create_result", None),
        current_year=academic_year_of(date.today()),
        class_names=sorted({name for (name,) in db.session.query(StudentProfile.class_name).distinct() if name},
                           key=filter_guard.class_grade_order),
        mail_ready=email_notify.smtp_ready(),
    )


def _temporary_password(user):
    """管理員重設密碼時產生的臨時密碼：12 碼、英文和數字都有、去掉容易看錯的 0／O、1／l。"""
    import secrets
    from app.services import password_policy
    letters, digits = "abcdefghjkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ", "23456789"
    while True:
        chars = [secrets.choice(letters) for _ in range(8)] + [secrets.choice(digits) for _ in range(4)]
        secrets.SystemRandom().shuffle(chars)
        password = "".join(chars)
        if not password_policy.check(password, user):
            return password


# ┌ 送出動作：新增一位學生（2026-11-26 走查：原本只能整批匯入，轉學生或漏建的一位也要做一份檔案）。（屬於「帳號管理」頁面上的按鈕或表單；函式名 create_student_account）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /admin/accounts/student
# │ 誰能用：系統管理員（看上面的 @role_required）
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、學生基本資料（StudentProfile）、使用者帳號（User）
# │ 主要規則在：app/services/password_policy.py 的 check()、app/services/student_batch_import.py 的 create_students()、app/services/student_batch_import.py 的 existing_class_names()、app/services/student_batch_import.py 的 validate()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 A-03 帳號管理｜程式（送出動作）
@admin_bp.post("/admin/accounts/student")
@role_required("admin")
def create_student_account():
    """新增一位學生（2026-11-26 走查：原本只能整批匯入，轉學生或漏建的一位也要做一份檔案）。
    檢查規則和批次匯入相同；建好後產生臨時密碼，只顯示一次。"""
    from app.services import student_batch_import as batch
    row = {"line": 1, "學號": (request.form.get("student_no") or "").strip(),
           "姓名": (request.form.get("display_name") or "").strip(),
           "班級": (request.form.get("class_name") or "").strip(),
           "入學學年度": (request.form.get("admission_year") or "").strip(),
           "學校信箱": (request.form.get("school_email") or "").strip()}
    problems = batch.validate([row])[0]["errors"]
    # 12-02 夜間走查（CHF-04）：單筆新增以前打不存在的班級也建立，導師看不到這位學生。
    # 只收系統裡已有的班級；全新的班級請用批次新增學生（整班一起建）。
    if row["班級"] and len(row["班級"]) <= 50 and row["班級"] not in batch.existing_class_names():
        problems.append(f"班級「{row['班級']}」不在系統裡，請從清單挑現有班級（整個新班級請用「批次新增學生」）")
    if problems:
        session["student_create_result"] = {"error": "、".join(problems), "form": row}
        return redirect(url_for("admin.accounts") + "#student-create")
    # 12-28 大測試 A-03：同一份表單連送（連點、網路慢重按）時，兩次都通過上面的檢查，第二次寫入撞到學號唯一鍵變成 500。
    # 撞到就照「學號已經有帳號」回錯誤訊息；沒有建立成功時也不往下走（往下會重設既有帳號的密碼）。
    from sqlalchemy.exc import IntegrityError
    try:
        created = batch.create_students(get_current_user(), [row])[0]
    except IntegrityError:
        db.session.rollback()
        created = 0
    if not created:
        db.session.rollback()
        session["student_create_result"] = {"error": "這個學號已經有帳號了", "form": row}
        return redirect(url_for("admin.accounts") + "#student-create")
    account = User.query.filter_by(username=row["學號"]).one()
    password = _temporary_password(account)
    account.set_password(password)
    # 到這一行才真的存進資料庫（前面都只是準備）
    db.session.commit()
    session["password_reset_result"] = {"user_id": account.id, "name": account.display_name,
                                        "username": account.username, "password": password, "created": True}
    return redirect(url_for("admin.accounts", uid=account.id) + "#account-list")


# ┌ 送出動作：2026-11-26 管理員走查：學生或老師忘記密碼時，管理員原本完全沒辦法處理。（屬於「帳號管理」頁面上的按鈕或表單；函式名 reset_password）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /admin/accounts/<int:user_id>/reset-password
# │ 誰能用：系統管理員（看上面的 @role_required）
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、使用者帳號（User）
# │ 主要規則在：app/services/audit_service.py 的 record()、app/services/login_guard.py 的 locked_usernames()、app/services/login_guard.py 的 unlock()、app/services/password_policy.py 的 check()、app/services/staff_accounts.py 的 require_can_manage()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 A-03 帳號管理｜程式（送出動作）
@admin_bp.post("/admin/accounts/<int:user_id>/reset-password")
@role_required("admin")
def reset_password(user_id):
    """2026-11-26 管理員走查：學生或老師忘記密碼時，管理員原本完全沒辦法處理。
    重設後產生一組臨時密碼，只在這一次畫面顯示；同時解除登入鎖定，請對方登入後到「修改密碼」換掉。"""
    from app.services import login_guard
    actor = get_current_user()
    account = db.session.get(User, user_id)
    if not account:
        # 找不到這筆資料，顯示「找不到」（404）
        abort(404)
    staff_accounts.require_can_manage(get_current_user(), account)  # 主管理員與其他管理員的限制（11-26）
    if account.id == actor.id:
        # 送來的資料格式不對，顯示錯誤（400）
        abort(400, description="自己的密碼請到右上角「修改密碼」更改。")
    # 12-03 使用者：「這裡放上可以輸入密碼的部分」——管理員可以自己打新密碼（照一般密碼規則檢查）；留空照舊產生臨時密碼
    custom = (request.form.get("new_password") or "").strip()
    if custom:
        from app.services import password_policy
        problems = password_policy.check(custom, account)
        if problems:
            flash(f"沒有重設 {account.display_name}（{account.username}）的密碼：" + " ".join(problems), "error")
            return redirect(url_for("admin.accounts", uid=account.id) + f"#account-{account.id}")  # 12-03：只列這個帳號，不然人在第 2 頁以後時結果看不到
    password = custom or _temporary_password(account)
    account.set_password(password)
    if account.username in login_guard.locked_usernames():
        login_guard.unlock(actor, account)
    audit_service.record(actor, "account.reset_password", "user", account.id,
                         detail={"username": account.username, "custom": bool(custom)})  # 只記有沒有自訂，不記密碼
    # 到這一行才真的存進資料庫（前面都只是準備）
    db.session.commit()
    session["password_reset_result"] = {"user_id": account.id, "name": account.display_name,
                                        "username": account.username, "password": password, "custom": bool(custom)}
    return redirect(url_for("admin.accounts", uid=account.id) + f"#account-{account.id}")  # 12-03：只列這個帳號，不然人在第 2 頁以後時結果看不到


# 此流程記錄人工核對信箱的結果，實際寄送要由寄信功能另行處理。
# ┌ 送出動作：B30：沒有寄信帳號時，學生收不到確認信；管理員當面核對學生的備用信箱後代為確認。（屬於「帳號管理」頁面上的按鈕或表單；函式名 confirm_backup_email）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /admin/accounts/<int:user_id>/backup-email/confirm
# │ 誰能用：系統管理員（看上面的 @role_required）
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、使用者帳號（User）
# │ 主要規則在：app/services/backup_email.py 的 admin_confirm()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 A-03 帳號管理｜程式（送出動作）
@admin_bp.post("/admin/accounts/<int:user_id>/backup-email/confirm")
@role_required("admin")
def confirm_backup_email(user_id):
    """B30：沒有寄信帳號時，學生收不到確認信；管理員當面核對學生的備用信箱後代為確認。"""
    account = db.session.get(User, user_id)
    if account is None:
        # 找不到這筆資料，顯示「找不到」（404）
        abort(404)
    if backup_email.admin_confirm(get_current_user(), account, request.form.get("address")):
        # 到這一行才真的存進資料庫（前面都只是準備）
        db.session.commit()
        session["backup_email_result"] = {"ok": f"已確認 {account.display_name} 的備用信箱。"}
    else:
        db.session.rollback()
        session["backup_email_result"] = {"error": f"{account.display_name} 的備用信箱剛剛換過或已經確認，請重新核對。"}
    return redirect(url_for("admin.accounts") + "#backup-pending")


def _staff_domain():
    from app.services import google_workspace
    return google_workspace.settings()["staff_domain"]


# ┌ 送出動作：新增老師、科辦、管理員帳號（不限人數）；科辦要選職稱。（屬於「帳號管理」頁面上的按鈕或表單；函式名 create_staff_account）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /admin/accounts/staff
# │ 誰能用：系統管理員（看上面的 @role_required）
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、系統設定（SystemSetting）、使用者帳號（User）、使用者身分組（UserIdentity）
# │ 主要規則在：app/services/google_workspace.py 的 settings()、app/services/staff_accounts.py 的 create()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 A-03 帳號管理｜程式（送出動作）
@admin_bp.post("/admin/accounts/staff")
@role_required("admin")
def create_staff_account():
    """新增老師、科辦、管理員帳號（不限人數）；科辦要選職稱。"""
    from app.services import staff_accounts
    try:
        account = staff_accounts.create(get_current_user(), request.form, _staff_domain())
    except ValueError as error:
        db.session.rollback()
        session["staff_account_result"] = {"error": str(error)}
        return redirect(url_for("admin.accounts") + "#staff-create")
    # 到這一行才真的存進資料庫（前面都只是準備）
    db.session.commit()
    title = f"（{account.job_title}）" if account.job_title else ""
    session["staff_account_result"] = {"created": f"已建立 {account.display_name}{title}，帳號 {account.username}。"}
    return redirect(url_for("admin.accounts") + "#staff-create")


# ┌ 送出動作：按下「設定」類按鈕後的處理（屬於「帳號管理」頁面上的按鈕或表單；函式名 set_job_title）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /admin/accounts/<int:user_id>/job-title
# │ 誰能用：系統管理員（看上面的 @role_required）
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、使用者帳號（User）、使用者身分組（UserIdentity）
# │ 主要規則在：app/services/staff_accounts.py 的 require_can_manage()、app/services/staff_accounts.py 的 set_title()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 A-03 帳號管理｜程式（送出動作）
@admin_bp.post("/admin/accounts/<int:user_id>/job-title")
@role_required("admin")
def set_job_title(user_id):
    from app.services import staff_accounts
    account = db.session.get(User, user_id)
    if not account:
        # 找不到這筆資料，顯示「找不到」（404）
        abort(404)
    staff_accounts.require_can_manage(get_current_user(), account)  # 主管理員與其他管理員的限制（11-26）
    try:
        staff_accounts.set_title(get_current_user(), account, request.form.get("job_title"),
                                 request.form.get("job_title_other"))
    except ValueError as error:
        db.session.rollback()
        # 送來的資料格式不對，顯示錯誤（400）
        abort(400, description=str(error))
    # 到這一行才真的存進資料庫（前面都只是準備）
    db.session.commit()
    # 處理完跳到「帳號管理」（A-03）
    return redirect(url_for("admin.accounts"))


# ┌ 送出動作：管理者匯入入學學年度：每行「學號,入學學年度」（逗號或空白分隔）。學生不能自己填（主持人 2026-10-10）。（屬於「帳號管理」頁面上的按鈕或表單；函式名 import_admission_years）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /admin/accounts/admission-years
# │ 誰能用：系統管理員（看上面的 @role_required）
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、學生基本資料（StudentProfile）
# │ 主要規則在：app/services/journey_service.py 的 academic_year_of()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 A-03 帳號管理｜程式（送出動作）
@admin_bp.post("/admin/accounts/admission-years")
@role_required("admin")
def import_admission_years():
    """管理者匯入入學學年度：每行「學號,入學學年度」（逗號或空白分隔）。學生不能自己填（主持人 2026-10-10）。"""
    actor = get_current_user()
    current = academic_year_of(date.today())
    updated, problems = 0, []
    for number, line in enumerate(request.form.get("rows", "").splitlines(), start=1):
        parts = line.replace(",", " ").replace("，", " ").split()
        if not parts:
            continue
        if len(parts) != 2 or not parts[1].isdigit():
            problems.append(f"第 {number} 行看不懂：{line.strip()[:40]}")
            continue
        student_no, year = parts[0], int(parts[1])
        profile = StudentProfile.query.filter_by(student_no=student_no).first()
        if not profile:
            problems.append(f"第 {number} 行找不到學號 {student_no[:20]}")
            continue
        if not current - 7 <= year <= current:
            problems.append(f"第 {number} 行入學學年度 {year} 不在最近 8 個學年度內")
            continue
        if profile.admission_year != year:
            db.session.add(AuditLog(user_id=actor.id, action="student_profile.admission_year",
                                    target_type="student_profile", target_id=profile.id,
                                    detail_json={"from": profile.admission_year, "to": year}))
            profile.admission_year = year
            updated += 1
    # 到這一行才真的存進資料庫（前面都只是準備）
    db.session.commit()
    session["admission_import"] = {"updated": updated, "problems": problems[:50]}
    # 處理完跳到「帳號管理」（A-03）
    return redirect(url_for("admin.accounts"))


# ┌ 送出動作：按下「切換開關」類按鈕後的處理（屬於「帳號管理」頁面上的按鈕或表單；函式名 toggle_account_active）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /admin/accounts/<int:user_id>/toggle-active
# │ 誰能用：系統管理員（看上面的 @role_required）
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、使用者帳號（User）
# │ 主要規則在：app/services/audit_service.py 的 record()、app/services/staff_accounts.py 的 require_can_manage()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 A-03 帳號管理｜程式（送出動作）
@admin_bp.post("/admin/accounts/<int:user_id>/toggle-active")
@role_required("admin")
def toggle_account_active(user_id):
    actor = get_current_user()
    account = db.session.get(User, user_id)
    if not account:
        # 找不到這筆資料，顯示「找不到」（404）
        abort(404)
    staff_accounts.require_can_manage(get_current_user(), account)  # 主管理員與其他管理員的限制（11-26）
    if account.id == actor.id:
        # 送來的資料格式不對，顯示錯誤（400）
        abort(400, description="不能停用自己正在使用的管理員帳號。")
    account.is_active = not account.is_active
    # 2026-11-18：停用、重新啟用會影響對方能不能登入，要留操作紀錄（原本沒記）
    audit_service.record(actor, "account.activate" if account.is_active else "account.deactivate", "user", account.id)
    # 到這一行才真的存進資料庫（前面都只是準備）
    db.session.commit()
    # 12-01 走查：原本停用、重新啟用後沒有任何提示，也沒捲回那一列
    flash(f"已{'重新啟用' if account.is_active else '停用'} {account.display_name}（{account.username}）。")
    return redirect(url_for("admin.accounts", uid=account.id) + f"#account-{account.id}")


# ┌ 送出動作：使用者手機遺失、又沒有備用碼時，管理員重設；對方下次登入要重新設定。管理員自己的請用 flask reset-2fa。（屬於「帳號管理」頁面上的按鈕或表單；函式名 reset_two_factor）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /admin/accounts/<int:user_id>/reset-two-factor
# │ 誰能用：系統管理員（看上面的 @role_required）
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、系統設定（SystemSetting）、使用者帳號（User）、備用驗證碼（UserBackupCode）、通行金鑰（UserPasskey）
# │ 主要規則在：app/services/feature_switches.py 的 closed_response()、app/services/feature_switches.py 的 is_enabled()、app/services/staff_accounts.py 的 require_can_manage()、app/services/two_factor.py 的 reset()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 A-03 帳號管理｜程式（送出動作）
@admin_bp.post("/admin/accounts/<int:user_id>/reset-two-factor")
@role_required("admin")
def reset_two_factor(user_id):
    """使用者手機遺失、又沒有備用碼時，管理員重設；對方下次登入要重新設定。管理員自己的請用 flask reset-2fa。"""
    from app.services import feature_switches, two_factor
    if not feature_switches.is_enabled("two_factor"):
        return feature_switches.closed_response("two_factor")
    target = db.session.get(User, user_id)
    if target is None:
        # 找不到這筆資料，顯示「找不到」（404）
        abort(404)
    staff_accounts.require_can_manage(get_current_user(), target)  # 主管理員與其他管理員的限制（11-26）
    two_factor.reset(target, get_current_user())
    # 到這一行才真的存進資料庫（前面都只是準備）
    db.session.commit()
    # 處理完跳到「帳號管理」（A-03）
    return redirect(url_for("admin.accounts"))


# ┌ 送出動作：密碼或驗證碼錯太多次被鎖住時，管理員確認是本人後解除；之前的錯誤次數歸零。（屬於「帳號管理」頁面上的按鈕或表單；函式名 unlock_login）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /admin/accounts/<int:user_id>/unlock-login
# │ 誰能用：系統管理員（看上面的 @role_required）
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、使用者帳號（User）
# │ 主要規則在：app/services/login_guard.py 的 unlock()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 A-03 帳號管理｜程式（送出動作）
@admin_bp.post("/admin/accounts/<int:user_id>/unlock-login")
@role_required("admin")
def unlock_login(user_id):
    """密碼或驗證碼錯太多次被鎖住時，管理員確認是本人後解除；之前的錯誤次數歸零。"""
    from app.services import login_guard
    target = db.session.get(User, user_id)
    if target is None:
        # 找不到這筆資料，顯示「找不到」（404）
        abort(404)
    login_guard.unlock(get_current_user(), target)
    # 到這一行才真的存進資料庫（前面都只是準備）
    db.session.commit()
    # 處理完跳到「帳號管理」（A-03）
    return redirect(url_for("admin.accounts"))


# ┌ 送出動作：學生班級：Google 登入自動建立的學生沒有班級，導師就看不到他們（2026-11-18 四角色實測）。（屬於「帳號管理」頁面上的按鈕或表單；函式名 set_student_class）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /admin/accounts/<int:user_id>/class-name
# │ 誰能用：系統管理員（看上面的 @role_required）
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、導師班級關係（ClassAdvisor）、學生基本資料（StudentProfile）、使用者帳號（User）
# │ 主要規則在：app/services/student_batch_import.py 的 existing_class_names()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 A-03 帳號管理｜程式（送出動作）
@admin_bp.post("/admin/accounts/<int:user_id>/class-name")
@role_required("admin")
def set_student_class(user_id):
    """學生班級：Google 登入自動建立的學生沒有班級，導師就看不到他們（2026-11-18 四角色實測）。"""
    actor = get_current_user()
    account = db.session.get(User, user_id)
    if not account or account.role != "student" or not account.student_profile:
        # 找不到這筆資料，顯示「找不到」（404）
        abort(404)
    class_name = " ".join(request.form.get("class_name", "").split())
    if not class_name:
        # 送來的資料格式不對，顯示錯誤（400）
        abort(400, description="請填寫班級，例如「資管科三甲」。")
    if len(class_name) > 50:
        abort(400, description="班級名稱最多 50 個字。")
    old_name = account.student_profile.class_name
    from app.services import student_batch_import as batch
    from app.models import ClassAdvisor
    known = batch.existing_class_names() | {row.class_name for row in ClassAdvisor.query.all() if row.class_name}
    if old_name != class_name and class_name not in known:
        # 12-02 第四輪走查（N-1）：改班級不檢查，打錯一個字學生就從導師名單消失；和新增一位學生、指派導師同一條規則
        flash(f"「{class_name}」目前沒有這個班級，班級沒有改。請從現有班級挑，新班級要先用批次新增學生建立。", "warning")
        return redirect(url_for("admin.accounts") + f"#account-{account.id}")
    if old_name != class_name:
        account.student_profile.class_name = class_name
        db.session.add(AuditLog(user_id=actor.id, action="student.class_name.update", target_type="user",
                                target_id=account.id, detail_json={"from": old_name, "to": class_name}))
        # 到這一行才真的存進資料庫（前面都只是準備）
        db.session.commit()
        # 畫面上方跳出的提示訊息：要改字就改引號裡的中文
        flash(f"已把 {account.display_name} 的班級改成「{class_name}」。")  # 12-01 走查
    return redirect(url_for("admin.accounts") + f"#account-{account.id}")


# ┌ 送出動作：按下「綁定」類按鈕後的處理（屬於「帳號管理」頁面上的按鈕或表單；函式名 bind_school_email）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /admin/accounts/<int:user_id>/school-email
# │ 誰能用：系統管理員（看上面的 @role_required）
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、系統設定（SystemSetting）、使用者帳號（User）
# │ 主要規則在：app/services/google_workspace.py 的 settings()、app/services/staff_accounts.py 的 require_can_manage()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 A-03 帳號管理｜程式（送出動作）
@admin_bp.post("/admin/accounts/<int:user_id>/school-email")
@role_required("admin")
def bind_school_email(user_id):
    actor = get_current_user()
    account = db.session.get(User, user_id)
    if not account:
        # 找不到這筆資料，顯示「找不到」（404）
        abort(404)
    staff_accounts.require_can_manage(get_current_user(), account)  # 主管理員與其他管理員的限制（11-26）
    if account.role != "student":
        return _bind_staff_email(actor, account)
    school_account = request.form.get("school_account", "").strip().lower()
    student_no = (account.student_profile.student_no if account.student_profile else account.username).lower()
    if school_account and (not re.fullmatch(r"[a-z0-9._-]+", school_account) or school_account != student_no):
        # 送來的資料格式不對，顯示錯誤（400）
        abort(400, description="學校信箱帳號須與此學生的學號相同。")
    email = f"{school_account}@stu.ukn.edu.tw" if school_account else ""
    if email and User.query.filter(db.func.lower(User.email) == email, User.id != account.id).first():
        abort(400, description="此學校信箱已綁定其他帳號。")
    if account.email != (email or None):
        old_email = account.email
        account.email = email or None
        account.google_sub = None
        db.session.add(AuditLog(user_id=actor.id, action="student.school_email.update",
                                target_type="user", target_id=account.id,
                                detail_json={"from": old_email, "to": account.email}))
        # 到這一行才真的存進資料庫（前面都只是準備）
        db.session.commit()
    # 處理完跳到「帳號管理」（A-03）
    return redirect(url_for("admin.accounts"))


def _bind_staff_email(actor, account):
    """老師、科辦、管理員：填完整的學校信箱，只接受「Google 登入設定」裡的教職員網域。"""
    from app.services import google_workspace
    domain = google_workspace.settings()["staff_domain"]
    if "school_email" not in request.form:
        abort(400, description="教職員請填完整的學校信箱（學號欄位只給學生用）。")
    email = request.form.get("school_email", "").strip().lower()
    if email and (not re.fullmatch(r"[a-z0-9._-]+@" + re.escape(domain), email)):
        abort(400, description=f"教職員信箱須為 @{domain}（可在「Google 登入設定」修改網域）。")
    if email and User.query.filter(db.func.lower(User.email) == email, User.id != account.id).first():
        abort(400, description="此學校信箱已綁定其他帳號。")
    if account.email != (email or None):
        old_email = account.email
        account.email = email or None
        account.google_sub = None
        db.session.add(AuditLog(user_id=actor.id, action="staff.school_email.update", target_type="user",
                                target_id=account.id, detail_json={"from": old_email, "to": account.email}))
        db.session.commit()
    return redirect(url_for("admin.accounts"))


# ┌ Google 登入設定
# │ 這是什麼：使用者打開就會看到的頁面；學校 Google Workspace 一鍵登入：開關、學生第一次登入自動建帳號、教職員網域；看誰用 Google 登入過。
# │ 網址：GET、POST /admin/google-workspace
# │ 誰能用：系統管理員（看上面的 @role_required）
# │ 畫面檔：app/templates/admin_google_workspace.html
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、系統設定（SystemSetting）、使用者帳號（User）
# │ 主要規則在：app/services/google_workspace.py 的 save_settings()、app/services/google_workspace.py 的 settings()、app/services/school_google_login.py 的 configured()、app/services/storage_service.py 的 active_backend_name()、app/services/storage_service.py 的 check_settings()、app/services/storage_service.py 的 last_check()……
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/admin_google_workspace.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 A-04 Google 登入設定｜程式
@admin_bp.route("/admin/google-workspace", methods=["GET", "POST"])
@role_required("admin")
def google_workspace_page():
    """學校 Google Workspace 一鍵登入：開關、學生第一次登入自動建帳號、教職員網域；看誰用 Google 登入過。"""
    from app.services import google_workspace, school_google_login
    error = None
    if request.method == "POST":
        try:
            google_workspace.save_settings(request.form, get_current_user())
            # 處理完跳到「Google 登入設定」（A-04）
            return redirect(url_for("admin.google_workspace_page", saved=1))
        except ValueError as exc:
            error = str(exc)
    config = current_app.config
    oauth = {"client_id": bool(config.get("GOOGLE_OAUTH_CLIENT_ID")),
             "client_secret": bool(config.get("GOOGLE_OAUTH_CLIENT_SECRET")),
             "redirect_uri": config.get("GOOGLE_LOGIN_REDIRECT_URI") or ""}
    linked = (User.query.filter(User.google_sub.isnot(None)).order_by(User.updated_at.desc()).limit(50).all())
    auto_created = {row.target_id for row in AuditLog.query.filter_by(action="user.google_auto_create").all()}
    return render_template("admin_google_workspace.html", user=get_current_user(), settings=google_workspace.settings(),
                           oauth=oauth, ready=school_google_login.configured(config), linked=linked,
                           auto_created=auto_created, student_domain=school_google_login.DOMAIN,
                           drive=_drive_status(), error=error), (400 if error else 200)


def _drive_status():
    """Google 登入設定頁也顯示雲端硬碟存放狀態，詳細設定與測試連線在「檔案存放設定」。"""
    from app.services import storage_service
    checks = storage_service.check_settings(current_app.config)
    last = storage_service.last_check(current_app)
    return {"active": storage_service.active_backend_name(),
            "connected": storage_service.token_holder(current_app).connected,
            "problems": sum(1 for item in checks if not item["ok"]),
            "last_ok": None if last is None else last["ok"]}


# ┌ 送審檢查清單
# │ 這是什麼：使用者打開就會看到的頁面
# │ 網址：GET、POST /admin/project-types
# │ 誰能用：系統管理員（看上面的 @role_required）
# │ 畫面檔：app/templates/admin_rules.html
# │ 讀寫的資料表：專題類型（ProjectType）
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/admin_rules.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 A-05 送審檢查清單｜程式
@admin_bp.route("/admin/project-types", methods=["GET", "POST"])
@role_required("admin")
def project_types():
    if request.method == "POST":
        code = request.form.get("code", "").strip().lower()
        name = request.form.get("name", "").strip()
        try:
            school_year = int(request.form.get("school_year", ""))
        except ValueError:
            abort(400, description="學年度要填數字。")
        if not 1 <= school_year <= 999:  # 12-01 防呆：以前負數、超大數字都收
            # 送來的資料格式不對，顯示錯誤（400）
            abort(400, description="學年度要填 1～999。")
        if code and not re.fullmatch(r"[a-z0-9_\-]+", code):  # 12-02 使用者：代碼打得進中文
            abort(400, description="代碼只能有英文字母、數字、底線和 -（例如 software），不能有中文或空白。")
        if not code or not name or ProjectType.query.filter_by(code=code).first():
            abort(400, description="清單類型的代碼與名稱都要填，而且不能和既有的重複。")
        _limit(code, ProjectType.code, "代碼")
        _limit(name, ProjectType.name, "清單類型名稱")
        db.session.add(
            ProjectType(code=code, name=name, school_year=school_year, is_active=True)
        )
        # 到這一行才真的存進資料庫（前面都只是準備）
        db.session.commit()
        # 處理完跳到「送審檢查清單」（A-05）
        return redirect(url_for("admin.project_types"))
    # 顯示畫面：app/templates/admin_rules.html
    return render_template(
        "admin_rules.html",
        user=get_current_user(),
        project_types=ProjectType.query.order_by(ProjectType.school_year.desc(), ProjectType.name.asc()).all(),
    )


# ┌ 送出動作：按下「切換開關」類按鈕後的處理（屬於「送審檢查清單」頁面上的按鈕或表單；函式名 toggle_project_type_active）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /admin/project-types/<int:project_type_id>/toggle-active
# │ 誰能用：系統管理員（看上面的 @role_required）
# │ 讀寫的資料表：專題類型（ProjectType）
# │ 現場要改的話：
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 A-05 送審檢查清單｜程式（送出動作）
@admin_bp.post("/admin/project-types/<int:project_type_id>/toggle-active")
@role_required("admin")
def toggle_project_type_active(project_type_id):
    project_type = db.session.get(ProjectType, project_type_id)
    if not project_type:
        # 找不到這筆資料，顯示「找不到」（404）
        abort(404)
    project_type.is_active = not project_type.is_active
    # 到這一行才真的存進資料庫（前面都只是準備）
    db.session.commit()
    # 處理完跳到「送審檢查清單」（A-05）
    return redirect(url_for("admin.project_types"))


# ┌ 送出動作：按下「新增」類按鈕後的處理（屬於「送審檢查清單」頁面上的按鈕或表單；函式名 create_requirement_template）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /admin/project-types/<int:project_type_id>/templates
# │ 誰能用：系統管理員（看上面的 @role_required）
# │ 讀寫的資料表：專題類型（ProjectType）、需求範本（RequirementTemplate）
# │ 現場要改的話：
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 A-05 送審檢查清單｜程式（送出動作）
@admin_bp.post("/admin/project-types/<int:project_type_id>/templates")
@role_required("admin")
def create_requirement_template(project_type_id):
    project_type = db.session.get(ProjectType, project_type_id)
    if not project_type:
        # 找不到這筆資料，顯示「找不到」（404）
        abort(404)
    name = request.form.get("name", "").strip()
    version = request.form.get("version", "").strip()
    if not name or not version:
        # 送來的資料格式不對，顯示錯誤（400）
        abort(400, description="清單名稱與版本都要填。")
    _limit(name, RequirementTemplate.name, "清單名稱")
    _limit(version, RequirementTemplate.version, "版本")
    db.session.add(
        RequirementTemplate(
            project_type_id=project_type.id,
            name=name,
            version=version,
            is_active=True,
        )
    )
    # 到這一行才真的存進資料庫（前面都只是準備）
    db.session.commit()
    # 處理完跳到「送審檢查清單」（A-05）
    return redirect(url_for("admin.project_types"))


# ┌ 送出動作：按下「切換開關」類按鈕後的處理（屬於「課程規則」頁面上的按鈕或表單；函式名 toggle_template_active）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /admin/templates/<int:template_id>/toggle-active
# │ 誰能用：系統管理員（看上面的 @role_required）
# │ 讀寫的資料表：需求範本（RequirementTemplate）
# │ 現場要改的話：
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 A-01 課程規則｜程式（送出動作）
@admin_bp.post("/admin/templates/<int:template_id>/toggle-active")
@role_required("admin")
def toggle_template_active(template_id):
    template = db.session.get(RequirementTemplate, template_id)
    if not template:
        # 找不到這筆資料，顯示「找不到」（404）
        abort(404)
    template.is_active = not template.is_active
    # 到這一行才真的存進資料庫（前面都只是準備）
    db.session.commit()
    # 處理完跳到「送審檢查清單」（A-05）
    return redirect(url_for("admin.project_types"))


# ┌ 送出動作：按下「新增」類按鈕後的處理（屬於「課程規則」頁面上的按鈕或表單；函式名 create_requirement_item）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /admin/templates/<int:template_id>/items
# │ 誰能用：系統管理員（看上面的 @role_required）
# │ 讀寫的資料表：需求項目（RequirementItem）、需求範本（RequirementTemplate）
# │ 現場要改的話：
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 A-01 課程規則｜程式（送出動作）
@admin_bp.post("/admin/templates/<int:template_id>/items")
@role_required("admin")
def create_requirement_item(template_id):
    template = db.session.get(RequirementTemplate, template_id)
    if not template:
        # 找不到這筆資料，顯示「找不到」（404）
        abort(404)
    title = request.form.get("title", "").strip()
    if not title:
        # 送來的資料格式不對，顯示錯誤（400）
        abort(400, description="檢查項目的標題要填。")
    _limit(title, RequirementItem.title, "檢查項目標題")
    description = request.form.get("description", "").strip()
    if len(description) > REQUIREMENT_DESCRIPTION_MAX:
        abort(400, description=f"說明最多 {REQUIREMENT_DESCRIPTION_MAX} 個字，現在是 {len(description)} 個字。")
    stage = request.form.get("stage", "midterm").strip() or "midterm"
    if stage not in REQUIREMENT_STAGES:  # 12-02 夜間走查（S1-14）：階段填 hack 也照存
        abort(400, description="階段只能選期中、第一次複評或第二次複評。")
    sort_order = _sort_order(request.form.get("sort_order"))
    if request.form.get("is_required", "on") not in ("on", "off"):  # 12-02 夜間走查：性質亂填以前默默當選填
        abort(400, description="性質只能選必填或選填。")
    db.session.add(
        RequirementItem(
            template_id=template.id,
            title=title,
            description=description or None,
            stage=stage,
            is_required=request.form.get("is_required", "on") == "on",
            sort_order=sort_order,
        )
    )
    # 到這一行才真的存進資料庫（前面都只是準備）
    db.session.commit()
    # 處理完跳到「送審檢查清單」（A-05）
    return redirect(url_for("admin.project_types"))


# ---------- 校系備審要求（二技招生資料 Agent 第一階段：管理者維護） ----------

PROGRAMS_AT_ONCE = 300      # 校系超過這麼多個，就先列一個學年度的一個管道
PROGRAMS_PER_PAGE = 30      # 一頁最多送出幾個校系（12-28 大測試 L-06：原本一頁送 300 個，單頁 HTML 將近 800 KB）


# ┌ 二技升學校系
# │ 這是什麼：使用者打開就會看到的頁面
# │ 網址：GET /admin/programs
# │ 誰能用：系統管理員（看上面的 @role_required）
# │ 畫面檔：app/templates/admin_programs.html
# │ 讀寫的資料表：招生規則版本（AdmissionProgram）
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/admin_programs.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 A-06 二技升學校系｜程式
@admin_bp.get("/admin/programs")
@role_required("admin")
def programs():
    from app.services.admission_required_forms import required_forms
    from app.services.admission_channel_agents import CHANNELS
    from app.services.admission_forms_agent import channel_of
    rows = AdmissionProgram.query.order_by(
        AdmissionProgram.status, AdmissionProgram.admission_year.desc(), AdmissionProgram.program_code).all()
    total, years = len(rows), sorted({row.admission_year for row in rows}, reverse=True)
    year, channel = request.args.get("year", type=int), request.args.get("channel")
    # 12-28 大測試 A-01：總覽的待辦卡點進來要直接看到待處理的那批。status=candidate 只留候選；
    # status=pending 只留「評分項目或報考資格還沒核對分類」的校系。沒帶 status 時和以前完全一樣。
    status = request.args.get("status") if request.args.get("status") in ("candidate", "pending") else ""
    if status == "candidate":
        rows = [row for row in rows if row.status == "candidate"]
    elif status == "pending":
        waiting_ids = {value for (value,) in db.session.query(AdmissionRequirementItem.rule_version_id).filter_by(
            mapping_status="pending").distinct()}
        waiting_ids |= {value for (value,) in db.session.query(AdmissionEligibilityRule.rule_version_id).filter_by(
            mapping_status="pending").distinct()}
        rows = [row for row in rows if row.id in waiting_ids]
    # 2026-12-13：全部管道補齊後有一千多個校系，一次全列頁面會打不開；太多時一次只列一個學年度的一個管道
    opened = next((row for row in rows if row.id == request.args.get("open", type=int)), None)
    if opened:
        year, channel = opened.admission_year, channel_of(opened)
    elif status and total > PROGRAMS_AT_ONCE and not year and rows:     # 有篩選時：挑待處理最多的那個學年度
        year = max(years, key=lambda value: sum(row.admission_year == value for row in rows))
    elif total > PROGRAMS_AT_ONCE and not year:     # 最新、而且已經有一批校系的學年度（只建了一兩個的先不算）
        year = next((value for value in years if sum(row.admission_year == value for row in rows) >= 20), years[0])
    if year:
        rows = [row for row in rows if row.admission_year == year]
    if total > PROGRAMS_AT_ONCE and channel not in CHANNELS and len(rows) > PROGRAMS_AT_ONCE:
        channel = channel_of(rows[0])
        if status:      # 有篩選時：挑待處理最多的那個管道
            tally = {}
            for row in rows:
                tally[channel_of(row)] = tally.get(channel_of(row), 0) + 1
            channel = max(tally, key=tally.get)
    if channel in CHANNELS:
        rows = [row for row in rows if channel_of(row) == channel]
    words = (request.args.get("q") or "").split()
    in_channel = rows
    if words:
        rows = [row for row in rows if all(word in f"{row.school_name} {row.department_name} {row.program_code}" for word in words)]
    per_page = min(PROGRAMS_PER_PAGE, PROGRAMS_AT_ONCE)
    listed, pages = len(rows), max(1, -(-len(rows) // per_page))
    page = min(max(request.args.get("page", 1, type=int), 1), pages)
    if opened:
        page = rows.index(opened) // per_page + 1 if opened in rows else 1
    schools = {row.school_name for row in rows}     # 只剩一所學校時，才給「整所核准」；數的是整所，不是只有搜到的那幾系
    waiting = [row for row in in_channel if row.school_name in schools and row.status == "candidate"] if (
        len(schools) == 1 and channel in CHANNELS and year) else []
    rows = rows[(page - 1) * per_page:page * per_page]
    # 顯示畫面：app/templates/admin_programs.html
    return render_template(
        "admin_programs.html",
        user=get_current_user(),
        programs=rows,
        listed=listed, page=page, pages=pages, words=" ".join(words), school_waiting=waiting,
        first_no=(page - 1) * per_page + 1,
        program_total=total, years=years, year=year, year_range=_year_range(), channel=channel, status=status,
        channels=[(key, row["label"]) for key, row in CHANNELS.items()],
        mappable=list(ALL_LABELS.items()),
        message=request.args.get("message"),
        compare=agent.compare_with_published,
        builtin_forms=required_forms,
    )


# ┌ 送出動作：按下「匯入」類按鈕後的處理（屬於「二技升學校系」頁面上的按鈕或表單；函式名 programs_import_seed）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /admin/programs/import-seed
# │ 誰能用：系統管理員（看上面的 @role_required）
# │ 讀寫的資料表：招生規則版本（AdmissionProgram）、招生規則項目（AdmissionRequirementItem）
# │ 主要規則在：app/services/admission_service.py 的 import_seed_programs()、app/services/admission_service.py 的 refresh_seed_details()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 A-06 二技升學校系｜程式（送出動作）
@admin_bp.post("/admin/programs/import-seed")
@role_required("admin")
def programs_import_seed():
    from app.services import admission_year
    # 12-17：指定了學年度就載入那一年的內建資料
    path = admission_year.bundled_file(admission_year.active())
    created = import_seed_programs(path) if path else import_seed_programs()
    updated = refresh_seed_details(path) if path else refresh_seed_details()
    parts = [f"已匯入 {created} 個志願" if created else "沒有新的志願"]
    if updated:
        parts.append(f"依核對過的簡章更新 {updated} 個項目")
    # 處理完跳到「二技升學校系」（A-06）
    return redirect(url_for("admin.programs", message="，".join(parts)))


# ┌ 送出動作：按下「切換開關」類按鈕後的處理（屬於「二技升學校系」頁面上的按鈕或表單；函式名 program_toggle_status）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /admin/programs/<int:program_id>/toggle-status
# │ 誰能用：系統管理員（看上面的 @role_required）
# │ 讀寫的資料表：招生規則版本（AdmissionProgram）、操作稽核紀錄（AuditLog）
# │ 主要規則在：app/services/audit_service.py 的 record()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 A-06 二技升學校系｜程式（送出動作）
@admin_bp.post("/admin/programs/<int:program_id>/toggle-status")
@role_required("admin")
def program_toggle_status(program_id):
    program = db.session.get(AdmissionProgram, program_id)
    if not program:
        # 找不到這筆資料，顯示「找不到」（404）
        abort(404)
    program.status = "candidate" if program.status == "published" else "published"
    if program.status == "published":
        admission_score_reader.approve_total(program)
    # 核准為正式後學生就看得到，要留操作紀錄（2026-11-18 補）
    audit_service.record(get_current_user(), "program.publish" if program.status == "published" else "program.unpublish",
                         "admission_program", program.id)
    # 到這一行才真的存進資料庫（前面都只是準備）
    db.session.commit()
    # 12-28 大測試 A-02：以前一律跳回預設的學年度第 1 頁、沒有任何提示，看不出有沒有核准成功。
    # 表單把原本的學年度、管道、搜尋字、頁碼、篩選帶回來，轉回同一個位置並說明結果。
    name = f"{program.school_name} {program.department_name}"
    message = (f"已核准 {name}，學生和老師現在查得到。" if program.status == "published"
               else f"已把 {name} 改回候選，學生和老師現在查不到。")
    back = {"year": request.form.get("year", type=int), "channel": (request.form.get("channel") or "")[:40] or None,
            "q": (request.form.get("q") or "")[:60] or None, "page": request.form.get("page", type=int),
            "status": request.form.get("status") if request.form.get("status") in ("candidate", "pending") else None}
    # 12-28：只看候選（status=candidate）時，剛核准的那一筆已經不在轉回的清單裡，網址就不帶 #program-編號
    # （帶了也找不到那張卡）；其他情況那一筆還在清單裡，照舊捲到它。
    anchor = "" if back["status"] == "candidate" and program.status != "candidate" else f"#program-{program.id}"
    # 處理完跳到「二技升學校系」（A-06）
    return redirect(url_for("admin.programs", message=message, **{key: value for key, value in back.items() if value})
                    + anchor)


# ┌ 送出動作：一次核准同一所學校、同一個管道的候選校系（屬於「二技升學校系」頁面；函式名 programs_approve_school）
# │ 網址：POST /admin/programs/approve-school
# │ 誰能用：管理員
# │ 讀寫的資料表：招生規則版本（AdmissionProgram）、操作稽核紀錄（AuditLog）
# │ 規則：2026-12-14 補：全部管道有兩千多個候選，一個一個按不完。一次只收一所學校；指定表件仍要另外核准。
# 功能 A-06 二技升學校系｜程式（送出動作）
@admin_bp.post("/admin/programs/approve-school")
@role_required("admin")
def programs_approve_school():
    from app.services.admission_forms_agent import channel_of
    school, channel = request.form.get("school", ""), request.form.get("channel", "")
    year = request.form.get("year", type=int)
    rows = [row for row in AdmissionProgram.query.filter_by(school_name=school, admission_year=year, status="candidate")
            if channel_of(row) == channel]
    if not rows:
        abort(404)
    for row in rows:
        row.status = "published"
        admission_score_reader.approve_total(row)
    audit_service.record(get_current_user(), "program.publish_school", "admission_program", rows[0].id,
                         detail={"school": school, "year": year, "channel": channel, "programs": [row.id for row in rows]})
    db.session.commit()
    return redirect(url_for("admin.programs", year=year, channel=channel, q=school,
                            message=f"已核准 {school} {len(rows)} 個校系，學生和老師現在查得到。指定表件要另外核准。"))


# ┌ 送出動作：核准或退回招生 Agent 擷取的簡章指定表件（屬於「二技升學校系」頁面；函式名 program_required_forms_review）
# │ 網址：POST /admin/programs/<int:program_id>/required-forms/<action>（action 是 confirm 或 reject）
# │ 誰能用：管理員
# │ 讀寫的資料表：簡章指定表件（AdmissionRequiredForm）、操作稽核紀錄（AuditLog）
# │ 規則：Agent 擷取的表件是「待核准」，學生看不到；管理員對過簡章按核准才生效，按退回就拿掉這批待核准的。
# │       已經核准的表件這裡不會動。
# 功能 A-06 二技升學校系｜程式（送出動作）
@admin_bp.post("/admin/programs/<int:program_id>/required-forms/<action>")
@role_required("admin")
def program_required_forms_review(program_id, action):
    program = db.session.get(AdmissionProgram, program_id)
    if not program or action not in ("confirm", "reject"):
        abort(404)
    pending = [row for row in program.required_form_rows if row.status == "pending"]
    if not pending:
        return redirect(url_for("admin.programs", open=program.id, message="沒有待核准的指定表件。"))
    labels = [row.label for row in pending]
    for row in pending:
        if action == "confirm":
            row.status = "confirmed"
        else:
            program.required_form_rows.remove(row)
    audit_service.record(get_current_user(), f"program.required_forms.{action}", "admission_program", program.id,
                         detail={"labels": labels})
    db.session.commit()
    done = "已核准，學生現在看得到" if action == "confirm" else "已退回，沒有存進系統"
    return redirect(url_for("admin.programs", open=program.id, message=f"指定表件 {len(labels)} 筆：{done}。"))


# ┌ 送出動作：按下「更新」類按鈕後的處理（屬於「二技升學校系」頁面上的按鈕或表單；函式名 program_item_update）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /admin/program-items/<int:item_id>
# │ 誰能用：系統管理員（看上面的 @role_required）
# │ 讀寫的資料表：招生規則項目（AdmissionRequirementItem）
# │ 現場要改的話：
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 A-06 二技升學校系｜程式（送出動作）
@admin_bp.post("/admin/program-items/<int:item_id>")
@role_required("admin")
def program_item_update(item_id):
    item = db.session.get(AdmissionRequirementItem, item_id)
    if not item:
        # 找不到這筆資料，顯示「找不到」（404）
        abort(404)
    categories = [key for key in request.form.getlist("categories") if key in ALL_LABELS]
    if not categories:
        # 送來的資料格式不對，顯示錯誤（400）
        abort(400, description="至少要對應一個資料類別")
    status = request.form.get("mapping_status", "pending")
    item.mapped_categories = ",".join(categories)
    item.mapping_status = status if status in {"confirmed", "pending"} else "pending"
    # 到這一行才真的存進資料庫（前面都只是準備）
    db.session.commit()
    # 12-28 L-06：清單分頁後要帶 open，才會回到有這個校系的那一頁
    return redirect(url_for("admin.programs", open=item.rule_version_id) + f"#program-{item.rule_version_id}")


# ┌ 送出動作：按下「更新」類按鈕後的處理（屬於「電子獎狀開關」頁面上的按鈕或表單；函式名 admission_eligibility_rule_update）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /admin/eligibility-rules/<int:rule_id>
# │ 誰能用：系統管理員（看上面的 @role_required）
# │ 讀寫的資料表：報考資格規則（AdmissionEligibilityRule）、操作稽核紀錄（AuditLog）
# │ 主要規則在：app/services/admission_eligibility_service.py 的 validate_eligibility_condition()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 A-13 電子獎狀開關｜程式（送出動作）
@admin_bp.post("/admin/eligibility-rules/<int:rule_id>")
@role_required("admin")
def admission_eligibility_rule_update(rule_id):
    rule = db.session.get(AdmissionEligibilityRule, rule_id)
    if not rule:
        # 找不到這筆資料，顯示「找不到」（404）
        abort(404)
    try:
        rule_group = int(request.form.get("rule_group", ""))
    except (TypeError, ValueError):
        abort(400, description="資格條件群組必須是正整數。")
    if rule_group < 1:
        # 送來的資料格式不對，顯示錯誤（400）
        abort(400, description="資格條件群組必須是正整數。")

    condition_type = request.form.get("condition_type", "").strip()
    operator = request.form.get("operator", "").strip()
    description = request.form.get("description", "").strip()
    source_url = request.form.get("source_url", "").strip() or None
    source_location = request.form.get("source_location", "").strip() or None
    mapping_status = request.form.get("mapping_status", "pending")
    if not description or len(description) > 2000:
        abort(400, description="請填寫資格原文或清楚的待核對說明（最多 2000 字）。")
    if mapping_status not in {"pending", "confirmed"}:
        abort(400, description="資格規則狀態不正確。")
    # 12-02 第二輪防呆（N4）：待核對狀態時各欄不檢查長度、網址可填 javascript:；依資料表欄位長度擋下
    for label, value, limit in (("條件種類", condition_type, 40), ("比較方式", operator, 30),
                                ("頁碼或章節位置", source_location or "", 150), ("簡章網址", source_url or "", 500)):
        if len(value) > limit:
            abort(400, description=f"{label}最多 {limit} 字，現在是 {len(value)} 字。")
    if source_url and urlparse(source_url).scheme not in {"http", "https"}:
        abort(400, description="簡章網址只能是 http:// 或 https:// 開頭的網址。")
    try:
        value_json = json.loads(request.form.get("value_json", "").strip() or "null")
    except (json.JSONDecodeError, TypeError):
        abort(400, description="條件內容必須是有效的 JSON。")

    if mapping_status == "confirmed":
        validation_error = validate_eligibility_condition(condition_type, operator, value_json)
        parsed_url = urlparse(source_url or "")
        if validation_error:
            abort(400, description=validation_error)
        if parsed_url.scheme not in {"http", "https"} or not parsed_url.netloc:
            abort(400, description="確認資格規則前，請填寫官方簡章網址。")
        if not source_location:
            abort(400, description="確認資格規則前，請填寫頁碼或章節位置。")

    before = {
        "condition_type": rule.condition_type,
        "operator": rule.operator,
        "mapping_status": rule.mapping_status,
        "source_url": rule.source_url,
        "source_location": rule.source_location,
    }
    rule.rule_group = rule_group
    rule.condition_type = condition_type or "unresolved"
    rule.operator = operator or "unresolved"
    rule.value_json = value_json
    rule.description = description
    rule.source_url = source_url
    rule.source_location = source_location
    rule.mapping_status = mapping_status
    rule.is_required = request.form.get("is_required") == "on"
    db.session.add(AuditLog(
        user_id=get_current_user().id,
        action="admission.eligibility_rule_updated",
        target_type="admission_eligibility_rule",
        target_id=rule.id,
        detail_json={
            "before": before,
            "after": {
                "condition_type": rule.condition_type,
                "operator": rule.operator,
                "mapping_status": rule.mapping_status,
                "source_url": rule.source_url,
                "source_location": rule.source_location,
            },
        },
    ))
    # 到這一行才真的存進資料庫（前面都只是準備）
    db.session.commit()
    return redirect(url_for("admin.programs", open=rule.rule_version_id) + f"#eligibility-rule-{rule.id}")


# ---------- 招生資料 Agent（系統亮點第二、三階段） ----------

AGENT_LIST_SIZE = 10

# ┌ 升學管道與簡章 Agent
# │ 這是什麼：使用者打開就會看到的頁面
# │ 網址：GET /admin/agent
# │ 誰能用：系統管理員（看上面的 @role_required）
# │ 畫面檔：app/templates/admin_agent.html
# │ 讀寫的資料表：招生規則版本（AdmissionProgram）、招生時程（AdmissionScheduleEvent）、AI 代理工作（AgentTask）、公開資料來源（PublicSource）、公開來源變更（PublicSourceChange）、公開來源檢查快照（PublicSourceSnapshot）、系統設定（SystemSetting）
# │ 主要規則在：app/services/admin_todos.py 的 failed_source_ids()、app/services/admission_schedule.py 的 schedule_groups()、app/services/agent_scheduler.py 的 status()、app/services/ai_gateway.py 的 ready()、app/services/journey_service.py 的 academic_year_of()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/admin_agent.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 A-07 升學管道與簡章 Agent｜程式
@admin_bp.get("/admin/agent")
@role_required("admin")
def agent_home():
    from app.models import AdmissionProgram
    from app.services.admission_schedule import schedule_groups
    from app.services.admin_todos import failed_source_ids
    # 11-30 手機長度：每一段先列最新 10 筆，?all=段名 才全列；檢查失敗的來源排最前面
    show_all = request.args.get("all") if request.args.get("all") in ("sources", "changes", "tasks") else None
    failed = failed_source_ids()
    sources = sorted(PublicSource.query.all(), key=lambda row: (row.id not in failed, -row.id))
    shown = sources if show_all == "sources" else sources[:AGENT_LIST_SIZE]
    latest = {}
    for source in shown:
        latest[source.id] = (PublicSourceSnapshot.query.filter_by(source_id=source.id)
                             .order_by(PublicSourceSnapshot.id.desc()).first())
    changes = (db.session.query(PublicSourceChange, PublicSourceSnapshot, PublicSource)
               .join(PublicSourceSnapshot, PublicSourceChange.snapshot_id == PublicSourceSnapshot.id)
               .join(PublicSource, PublicSourceSnapshot.source_id == PublicSource.id)
               .order_by(PublicSourceChange.id.desc())
               .limit(None if show_all == "changes" else AGENT_LIST_SIZE).all())
    change_total = PublicSourceChange.query.count()
    pending_changes = PublicSourceChange.query.filter(PublicSourceChange.status != "extracted").count()
    task_query = (AgentTask.query.filter(AgentTask.task_type.in_(["admission_source_search", "admission_source_check", "admission_extract", "agent_patrol"]))
                  .order_by(AgentTask.id.desc()))
    task_total = task_query.count()
    tasks = task_query.limit(50 if show_all == "tasks" else AGENT_LIST_SIZE).all()
    groups = schedule_groups()
    # 預設只展開「有東西等你決定」的那一段
    open_key = show_all or ("schedules" if groups else "changes" if pending_changes else None)
    # 顯示畫面：app/templates/admin_agent.html
    return render_template(
        "admin_agent.html",
        failed_sources=failed,
        schedule_groups=groups,
        open_key=open_key,
        source_total=len(sources),
        change_total=change_total,
        task_total=task_total,
        pending_changes=pending_changes,
        candidate_programs=AdmissionProgram.query.filter_by(status="candidate").count(),
        user=get_current_user(),
        sources=shown,
        latest=latest,
        changes=changes,
        tasks=tasks,
        # 11-27：擷取加權走 ai_gateway（本機 Ollama 也可以），狀態燈也照「AI 設定」判斷，不再只認 Gemini
        ai_ready=ai_gateway_ready(),
        auto_patrol=agent_scheduler.status(),
        keywords=current_app.config["AGENT_PROGRAM_KEYWORDS"],
        message=request.args.get("message"),
        error=request.args.get("error"),
        import_year=_default_import_year(),
        seed_years=_published_program_years(),
        forms=_school_forms_view(request.args.get("forms_year", type=int) or request.args.get("year", type=int)),
        channels=_channel_agents_view(request.args.get("channel_year", type=int), request.args.get("channel")),
    )


def _year_range():
    """管理員輸入學年度時可以填的範圍；規則在 app/services/agent_dispatch.py 的 year_range()。"""
    from app.services import agent_dispatch
    return agent_dispatch.year_range(_newest_year())


def _channel_agents_view(year=None, shown=None):
    """「招生管道 Agent」這一段要顯示的資料：五個管道的狀態，加上選的那個管道的學校清單。"""
    from app.services import admission_channel_agents as channel_agents
    from app.services import admission_forms_agent as forms
    from app.services import admission_year
    newest = _newest_year()
    low, high = _year_range()
    year = year if year and low <= year <= high else admission_year.active() or newest - 1     # 12-28：年度由管理員自己輸入
    cards = channel_agents.overview(year)
    forms_waiting = channel_agents.waiting_forms(year)
    for card in cards:
        card["forms_running"] = forms.latest_running(card["key"])
        card["forms_waiting"] = forms_waiting[card["key"]]
    current = next((card for card in cards if card["key"] == shown), None) or next(
        (card for card in cards if card["task"]), cards[0])
    return {"year_range": (low, high), "year": year, "cards": cards, "current": current, "labels": channel_agents.STATUS_LABELS}


def _school_forms_view(year=None):
    """「各校指定表件」這一段要顯示的資料：選的學年度最近一次結果，沒選就看最近跑過的那一年。"""
    from app.services import admission_forms_agent as forms
    years = forms.available_years()
    asked = year
    recent = forms.latest(year if year in years else None)
    year = year if year in years else recent.target_id if recent else years[0] if years else None
    running = forms.latest_running()
    rows = forms.results(year) if recent else []
    from app.services import admission_channel_agents as channel_agents
    from app.services.admission_agent_service import readable_error
    shown_year = asked or year or _newest_year()
    by_school = channel_agents.forms_by_school(shown_year)
    if not asked and not by_school:     # 沒指定學年度，而最新那年還沒有表件：改看有表件的最近一年
        for other in years:
            if by_school := channel_agents.forms_by_school(other):
                shown_year = other
                break
    return {"by_school": by_school, "shown_year": shown_year,
            "error": readable_error(recent.error_message or "") if recent else "",
            "year_range": _year_range(), "missing_year": asked if asked and asked not in years else None,
            "year": year, "task": recent, "running": running,
            "changes": forms.compare(year) if recent and recent.status == "succeeded" and year - 1 in years else [],
            **{status: [row for row in rows if row["status"] == status] for status in ("found", "none", "unreadable")}}


# ┌ 送出動作：讓 Agent 找某個學年度的各校指定表件（屬於「升學管道與簡章 Agent」頁面；函式名 agent_forms）
# │ 網址：POST /admin/agent/forms
# │ 誰能用：管理員
# │ 讀寫的資料表：簡章指定表件（AdmissionRequiredForm）、AI 代理工作（AgentTask）、操作稽核紀錄（AuditLog）
# │ 主要規則在：app/services/admission_forms_agent.py 的 start()、collect()
# 功能 A-07 升學管道與簡章 Agent｜程式（送出動作）
@admin_bp.post("/admin/agent/forms")
@role_required("admin")
def agent_forms():
    from app.services import admission_channel_agents as channel_agents
    from app.services import admission_forms_agent as forms
    year = request.form.get("year", type=int)
    if year not in forms.available_years():
        return redirect(url_for("admin.agent_home", error=f"{year or '這個'} 學年度還沒有校系資料，要先查招生管道，才能找指定表件。"))
    if not ai_gateway_ready():
        return redirect(url_for("admin.agent_home", error="AI 沒有開啟，請先到「AI 設定」啟用。"))
    channel = request.form.get("channel") or None      # 有給就只跑這個招生管道
    if channel and channel not in channel_agents.CHANNELS:
        abort(404)
    task = forms.start(get_current_user(), year, channel)
    if task is None:
        return redirect(url_for("admin.agent_home", error="指定表件 Agent 正在跑，請等它做完。"))
    audit_service.record(get_current_user(), "agent.school_forms", "admission_year", year, detail={"channel": channel})
    db.session.commit()
    return redirect(url_for("admin.agent_home", forms_year=year, _anchor="school-forms",
                            message=f"開始找 {year} 學年度的各校指定表件，重新整理可以看進度。"))


# ┌ 送出動作：讓一個招生管道的 Agent 開始查學校與科系（屬於「升學管道與簡章 Agent」頁面；函式名 agent_channel_start）
# │ 網址：POST /admin/agent/channels/<channel>（channel 是 skill、day、night、tech_transfer、univ_transfer）
# │ 誰能用：管理員
# │ 讀寫的資料表：招生規則版本（AdmissionProgram）、招生規則項目（AdmissionRequirementItem）、AI 代理工作（AgentTask）
# │ 主要規則在：app/services/admission_channel_agents.py 的 start()、run()；AI 的指示在 app/agent_skills/
# 功能 A-07 升學管道與簡章 Agent｜程式（送出動作）
@admin_bp.post("/admin/agent/channels/<channel>")
@role_required("admin")
def agent_channel_start(channel):
    from app.services import admission_channel_agents as channel_agents
    if channel not in channel_agents.CHANNELS:
        abort(404)
    year, school = request.form.get("year", type=int), (request.form.get("school") or "").strip()[:100] or None
    from app.services import agent_dispatch
    if agent_dispatch.year_problem(year, _newest_year()):
        return redirect(url_for("admin.agent_home", error=agent_dispatch.year_problem(year, _newest_year()) + "。", _anchor="channel-agents"))
    if not ai_gateway_ready():
        return redirect(url_for("admin.agent_home", error="AI 沒有開啟，請先到「AI 設定」啟用。"))
    name = channel_agents.CHANNELS[channel]["agent"]
    if channel_agents.start(get_current_user(), channel, year, school) is None:
        return redirect(url_for("admin.agent_home", channel=channel, channel_year=year, error=f"{name}正在跑，請等它做完。"))
    audit_service.record(get_current_user(), "agent.channel", "admission_year", year, detail={"channel": channel, "school": school})
    db.session.commit()
    return redirect(url_for("admin.agent_home", channel=channel, channel_year=year, _anchor="channel-agents",
                            message=f"{name}開始查 {year} 學年度{'的' + school if school else ''}，重新整理可以看進度。"))


# ┌ 送出動作：一次核准某個管道 Agent 找到的校系或指定表件（函式名 agent_channel_approve）
# │ 網址：POST /admin/agent/channels/<channel>/approve（what 是 programs 或 forms）
# │ 誰能用：管理員
# │ 規則：只有管理員按下去才生效；人工建立的候選不會一起核准。
# 功能 A-07 升學管道與簡章 Agent｜程式（送出動作）
@admin_bp.post("/admin/agent/channels/<channel>/approve")
@role_required("admin")
def agent_channel_approve(channel):
    from app.services import admission_channel_agents as channel_agents
    year, what = request.form.get("year", type=int), request.form.get("what")
    if channel not in channel_agents.CHANNELS or not year or what not in ("programs", "forms"):
        abort(404)
    if what == "programs":
        count = channel_agents.approve_programs(channel, year)
        message = f"已核准 {count} 個校系，學生現在看得到。"
    else:
        school = (request.form.get("school") or "").strip()[:100] or None
        count = channel_agents.approve_forms(channel, year, school)
        message = f"已核准{' ' + school + ' 的' if school else ''} {count} 筆指定表件，校系也開放的，學生現在看得到。"
    audit_service.record(get_current_user(), "agent.channel.approve", "admission_year", year,
                         detail={"channel": channel, "what": what, "count": count,
                                 **({"school": school} if what == "forms" and school else {})})
    db.session.commit()
    if what == "forms":     # 回到同一個學年度的表件清單，不要跳到沒有表件的那一年
        return redirect(url_for("admin.agent_home", channel=channel, channel_year=year, forms_year=year, _anchor="school-forms", message=message))
    return redirect(url_for("admin.agent_home", channel=channel, channel_year=year, _anchor="channel-agents", message=message))


# ┌ 顯示一個 Agent 的 SKILL.md 原文，讓人看得到它照什麼規則做事（函式名 agent_skill_file）
# │ 網址：GET /admin/agent/skills/<slug>；誰能用：管理員
# 功能 A-07 升學管道與簡章 Agent｜程式
@admin_bp.get("/admin/agent/skills/<slug>")
@role_required("admin")
def agent_skill_file(slug):
    from app.services import agent_skills
    if slug not in agent_skills.slugs():
        abort(404)
    return current_app.response_class(agent_skills.source(slug), mimetype="text/plain; charset=utf-8")


# ┌ 頁面：Agent 照什麼規則做事（唯讀，函式名 agent_rules_page）
# │ 這是什麼：把每個招生 Agent 現在用的技能檔攤開給老師、科辦看；只能看，不能改
# │ 網址：GET /agent/rules；誰能用：導師、科辦、系統管理員
# │ 畫面檔：app/templates/agent_rules.html
# │ 主要規則在：app/services/agent_org.py 的 public_rules()
# 功能 A-07 升學管道與簡章 Agent｜程式
@admin_bp.get("/agent/rules")
@role_required("teacher", "staff", "admin")
def agent_rules_page():
    from app.services import agent_org
    # 顯示畫面：app/templates/agent_rules.html
    return render_template("agent_rules.html", user=get_current_user(), rules=agent_org.public_rules())


# ┌ 頁面：Agent 組織圖（函式名 agent_org_page）
# │ 網址：GET /admin/agent/org；誰能用：管理員
# │ 畫面檔：app/templates/admin_agent_org.html
# │ 主要規則在：app/services/agent_org.py 的 team()（招生 Agent 讀 app/agent_skills/ 的 SKILL.md，其他小助手讀 ai_catalog.py）
# 功能 A-07 升學管道與簡章 Agent｜程式（Agent 組織圖）
@admin_bp.get("/admin/agent/org")
@role_required("admin")
def agent_org_page():
    from app.services import agent_dispatch, agent_org
    channels = _channel_agents_view()
    # 顯示畫面：app/templates/admin_agent_org.html
    return render_template("admin_agent_org.html", user=get_current_user(), chart=agent_org.team(channels["cards"]),
                           year=channels["year"], year_range=agent_dispatch.year_range(_newest_year()),
                           entry_years=agent_dispatch.entry_years(_newest_year()), form_sources=agent_dispatch.form_sources(),
                           known_schools=agent_dispatch.known_schools(), opened=request.args.get("open"), ai_ready=ai_gateway_ready("admission_agent"),
                           agents=agent_dispatch.AGENTS, dispatch=(shown := agent_dispatch.view(agent_dispatch.latest())),
                           guide=agent_dispatch.guide(shown),
                           auto_patrol=agent_scheduler.status(),
                           message=request.args.get("message"), error=request.args.get("error"))


# ┌ 送出動作：只查一所學校的一個招生管道；條件只用這一次，不改掉這個 Agent 已經存好的條件（函式名 agent_org_one）
# │ 網址：POST /admin/agent/org/one
# │ 誰能用：系統管理員
# │ 主要規則在：app/services/agent_dispatch.py 的 start()（once 參數）
# 功能 A-07 升學管道與簡章 Agent｜程式（送出動作）
@admin_bp.post("/admin/agent/org/one")
@role_required("admin")
def agent_org_one():
    from app.services import agent_dispatch
    from app.services.admission_channel_agents import CHANNELS
    school, channel = (request.form.get("school") or "").strip(), request.form.get("channel")
    if channel not in CHANNELS:
        return redirect(url_for("admin.agent_org_page", error="請從清單選招生管道。"))
    if not school or len(school) > 25 or re.search(r"[、，,;；\n]", school):
        return redirect(url_for("admin.agent_org_page", error="請填一所學校的完整校名（一次查一所）。"))
    if not ai_gateway_ready("admission_agent"):
        return redirect(url_for("admin.agent_org_page", error="AI 沒有開啟，請先到「AI 設定」啟用。"))
    year = request.form.get("year", type=int) if "year" in request.form else _channel_agents_view()["year"]
    if agent_dispatch.year_problem(year, _newest_year()):
        return redirect(url_for("admin.agent_org_page", error=agent_dispatch.year_problem(year, _newest_year()) + "。"))
    key = CHANNELS[channel]["skill"]
    if agent_dispatch.start(get_current_user(), [key], year, once={key: {"schools": [school]}}) is None:
        return redirect(url_for("admin.agent_org_page", error="上一批還在查，等它做完再查。"))
    return redirect(url_for("admin.agent_org_page", _anchor="org-progress"))


# ┌ 送出動作：把組織圖上勾到的 Agent 派去查，一個查完再換下一個（函式名 agent_org_dispatch）
# │ 網址：POST /admin/agent/org/dispatch（agents 可以一個、幾個或全部；year 是學年度）；誰能用：管理員
# │ 讀寫的資料表：AI 代理工作（AgentTask）、操作稽核紀錄（AuditLog）
# │ 主要規則在：app/services/agent_dispatch.py 的 start()
# 功能 A-07 升學管道與簡章 Agent｜程式（送出動作）
@admin_bp.post("/admin/agent/org/dispatch")
@role_required("admin")
def agent_org_dispatch():
    from app.services import agent_dispatch
    keys, year = request.form.getlist("agents"), request.form.get("year", type=int)
    if not keys or any(agent_dispatch.agent(key) is None for key in keys):
        return redirect(url_for("admin.agent_org_page", error="請先在圖上勾選要派的 Agent。"))
    if agent_dispatch.year_problem(year, _newest_year()):
        return redirect(url_for("admin.agent_org_page", error=agent_dispatch.year_problem(year, _newest_year()) + "。"))
    if all(agent_dispatch.agent(key)["ai"] and not ai_gateway_ready(agent_dispatch.feature_of(key)) for key in keys):
        return redirect(url_for("admin.agent_org_page", error="AI 沒有開啟，請先到「AI 設定」啟用。"))
    if agent_dispatch.start(get_current_user(), keys, year) is None:
        return redirect(url_for("admin.agent_org_page", error="上一批還在查，等它做完再派。"))
    return redirect(url_for("admin.agent_org_page", _anchor="org-progress"))


# ┌ 送出動作：存一個 Agent 的查詢條件；按的是「存起來並派這一個」就接著派出去（函式名 agent_org_condition）
# │ 網址：POST /admin/agent/org/<key>/condition；誰能用：管理員
# │ 讀寫的資料表：系統設定（SystemSetting）、AI 代理工作（AgentTask）、操作稽核紀錄（AuditLog）
# │ 主要規則在：app/services/agent_dispatch.py 的 clean_condition()、save_condition()、start()
# 功能 A-07 升學管道與簡章 Agent｜程式（送出動作）
@admin_bp.post("/admin/agent/org/<key>/condition")
@role_required("admin")
def agent_org_condition(key):
    from app.services import agent_dispatch
    if key not in agent_dispatch.AGENTS:
        abort(404)
    newest, label = _newest_year(), agent_dispatch.AGENTS[key]["label"]
    try:
        agent_dispatch.save_condition(key, agent_dispatch.clean_condition(key, request.form, newest), get_current_user())
    except ValueError as reason:
        db.session.rollback()
        return redirect(url_for("admin.agent_org_page", open=key, error=f"「{label}」的條件沒有存：{reason}。"))
    db.session.commit()
    if request.form.get("go") != "run":
        return redirect(url_for("admin.agent_org_page", message=f"「{label}」的條件存好了，之後派它都照這個查。"))
    if agent_dispatch.AGENTS[key]["ai"] and not ai_gateway_ready("admission_agent"):
        return redirect(url_for("admin.agent_org_page", error="條件存好了，但 AI 沒有開啟，請先到「AI 設定」啟用。"))
    year = request.form.get("batch_year", type=int)
    if agent_dispatch.year_problem(year, newest):
        return redirect(url_for("admin.agent_org_page", error=f"條件存好了，但還沒派出去：{agent_dispatch.year_problem(year, newest)}。"))
    if agent_dispatch.start(get_current_user(), [key], year) is None:
        return redirect(url_for("admin.agent_org_page", error="條件存好了，但上一批還在查，等它做完再派。"))
    return redirect(url_for("admin.agent_org_page", _anchor="org-progress"))


# ┌ 送出動作：正在查的做完就停，後面的不查（函式名 agent_org_stop）
# │ 網址：POST /admin/agent/org/stop；誰能用：管理員
# 功能 A-07 升學管道與簡章 Agent｜程式（送出動作）
@admin_bp.post("/admin/agent/org/stop")
@role_required("admin")
def agent_org_stop():
    from app.services import agent_dispatch
    task = agent_dispatch.running()
    if task:
        agent_dispatch.stop(task)
        audit_service.record(get_current_user(), "agent.dispatch_stop", "agent_task", task.id)
        db.session.commit()
    return redirect(url_for("admin.agent_org_page", _anchor="org-progress"))


# ┌ 組織圖每隔幾秒來問一次派工進度（函式名 agent_org_status）
# │ 網址：GET /admin/agent/org/status；誰能用：管理員
# 功能 A-07 升學管道與簡章 Agent｜程式（派工進度）
@admin_bp.get("/admin/agent/org/status")
@role_required("admin")
def agent_org_status():
    from app.services import agent_dispatch
    return jsonify(agent_dispatch.view(agent_dispatch.latest()) or {"running": False, "items": []})


def _published_program_years():
    """「① 手動建立」卡片：目前有哪些學年度的正式校系（11-26：原本寫死 115）。"""
    from app.models import AdmissionProgram
    rows = db.session.query(AdmissionProgram.admission_year).filter_by(status="published").distinct().all()
    return sorted(year for (year,) in rows if year)


def _newest_year():
    """下一屆二技招生的學年度：8 月起是「今年民國年＋1」（例如 2026-11 → 116）。
    12-02 夜：原本用 UTC 日期，臺灣 8/1 早上 8 點前還算舊學年度；改用臺灣日期，和導師範圍等其他地方一致。"""
    from app.services import admission_year
    return admission_year.entry_year()


def _default_import_year():
    """匯入校系時預設填的學年度。12-17：管理員在「年度資料檢查」指定了學年度，就是那一年。"""
    from app.services import admission_year
    return admission_year.active() or _newest_year()


# ┌ 送出動作：管理員按「從官方日程表更新」：下載招聯會官方日程表 PDF，不用 AI 讀出日程，存成候選等核准（11-26）。（屬於「升學管道與簡章 Agent」頁面上的按鈕或表單；函式名 agent_schedule_official_import）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /admin/agent/schedule/official-import
# │ 誰能用：系統管理員（看上面的 @role_required）
# │ 讀寫的資料表：招生時程（AdmissionScheduleEvent）、操作稽核紀錄（AuditLog）
# │ 主要規則在：app/services/official_schedule_import.py 的 import_year()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 A-07 升學管道與簡章 Agent｜程式（送出動作）
@admin_bp.post("/admin/agent/schedule/official-import")
@role_required("admin")
def agent_schedule_official_import():
    """管理員按「從官方日程表更新」：下載招聯會官方日程表 PDF，不用 AI 讀出日程，存成候選等核准（11-26）。"""
    from app.services import official_schedule_import
    try:
        year = int(request.form.get("year", ""))
    except ValueError:
        # 處理完跳到「升學管道與簡章 Agent」（A-07）
        return redirect(url_for("admin.agent_home", error="請輸入學年度（例如 116）。"))
    if not 100 <= year <= 200:
        # 處理完跳到「升學管道與簡章 Agent」（A-07）
        return redirect(url_for("admin.agent_home", error="學年度要是三位數的民國年，例如 116。"))
    message, ok = official_schedule_import.import_year(year, get_current_user())
    # 到這一行才真的存進資料庫（前面都只是準備）
    db.session.commit()
    key = "message" if ok else "error"
    # 處理完跳到「升學管道與簡章 Agent」（A-07）
    return redirect(url_for("admin.agent_home", **{key: message}, _anchor="candidate-schedules" if ok else "official-schedule"))


# ┌ 送出動作：按下「新增」類按鈕後的處理（屬於「升學管道與簡章 Agent」頁面上的按鈕或表單；函式名 agent_add_source）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /admin/agent/sources
# │ 誰能用：系統管理員（看上面的 @role_required）
# │ 讀寫的資料表：AI 代理工作（AgentTask）、公開資料來源（PublicSource）、公開來源變更（PublicSourceChange）、公開來源檢查快照（PublicSourceSnapshot）
# │ 主要規則在：app/services/admission_agent_service.py 的 add_source()、app/services/admission_agent_service.py 的 check_source()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 A-07 升學管道與簡章 Agent｜程式（送出動作）
@admin_bp.post("/admin/agent/sources")
@role_required("admin")
def agent_add_source():
    uploaded = request.files.get("file")
    try:
        if uploaded and uploaded.filename:
            safe_name = validate_upload_filename(uploaded.filename, {"pdf", "html", "htm"})
            content = uploaded.read()
            if not content:
                raise ValueError("檔案是空的")
            source = agent.add_source(request.form.get("name"), upload_name=safe_name)
            content_type = "application/pdf" if safe_name.lower().endswith(".pdf") else "text/html"
            agent.check_source(source, get_current_user(), content=content, content_type=content_type)
            # 處理完跳到「升學管道與簡章 Agent」（A-07）
            return redirect(url_for("admin.agent_home", message=f"已上傳「{source.name}」，可以按「擷取加權」"))
        name, url = (request.form.get("name") or "").strip(), request.form.get("url", "").strip()
        if len(name) > 150 or len(url) > 500:  # 12-02 夜間走查（S2-06）：以前默默截斷
            raise ValueError(f"來源名稱最多 150 個字（現在 {len(name)}）、網址最多 500 個字（現在 {len(url)}）。")
        source = agent.add_source(name, url=url)
    except ValueError as exc:
        # 處理完跳到「升學管道與簡章 Agent」（A-07）
        return redirect(url_for("admin.agent_home", error=str(exc)))
    # 處理完跳到「升學管道與簡章 Agent」（A-07）
    return redirect(url_for("admin.agent_home", message=f"已新增來源「{source.name}」，按「立即檢查」抓第一次"))


# ┌ 送出動作：處理頁面送出的資料（屬於「升學管道與簡章 Agent」頁面上的按鈕或表單；函式名 agent_check_source）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /admin/agent/sources/<int:source_id>/check
# │ 誰能用：系統管理員（看上面的 @role_required）
# │ 讀寫的資料表：AI 代理工作（AgentTask）、公開資料來源（PublicSource）、公開來源變更（PublicSourceChange）、公開來源檢查快照（PublicSourceSnapshot）
# │ 主要規則在：app/services/admission_agent_service.py 的 check_source()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 A-07 升學管道與簡章 Agent｜程式（送出動作）
@admin_bp.post("/admin/agent/sources/<int:source_id>/check")
@role_required("admin")
def agent_check_source(source_id):
    source = db.session.get(PublicSource, source_id)
    if not source or source.source_type != "url":
        # 找不到這筆資料，顯示「找不到」（404）
        abort(404)
    task = agent.check_source(source, get_current_user())
    if task.status != "succeeded":
        # 處理完跳到「升學管道與簡章 Agent」（A-07）
        return redirect(url_for("admin.agent_home", error=task.error_message))
    text = "內容有更新，已建立變更，可以擷取加權" if task.result_json["changed"] else "內容和上次一樣，沒有更新"
    # 處理完跳到「升學管道與簡章 Agent」（A-07）
    return redirect(url_for("admin.agent_home", message=f"「{source.name}」：{text}"))


# ┌ 送出動作：處理頁面送出的資料（屬於「升學管道與簡章 Agent」頁面上的按鈕或表單；函式名 agent_patrol）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /admin/agent/patrol
# │ 誰能用：系統管理員（看上面的 @role_required）
# │ 讀寫的資料表：報考資格規則（AdmissionEligibilityRule）、招生規則版本（AdmissionProgram）、招生規則項目（AdmissionRequirementItem）、招生時程（AdmissionScheduleEvent）、AI 代理工作（AgentTask）、公開資料來源（PublicSource）、公開來源變更（PublicSourceChange）、公開來源檢查快照（PublicSourceSnapshot）、學生基本資料（StudentProfile）、系統設定（SystemSetting）……
# │ 主要規則在：app/services/agent_patrol.py 的 run_patrol()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 A-07 升學管道與簡章 Agent｜程式（送出動作）
@admin_bp.post("/admin/agent/patrol")
@role_required("admin")
def agent_patrol():
    from app.services.agent_patrol import run_patrol
    result = run_patrol(get_current_user())
    # 處理完跳到「升學管道與簡章 Agent」（A-07）
    return redirect(url_for("admin.agent_home", message=result["summary"]))


# ┌ 送出動作：11-27：定期自動巡查的間隔（每季、每半年、每年或關閉）。（屬於「升學管道與簡章 Agent」頁面上的按鈕或表單；函式名 agent_auto_patrol）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /admin/agent/auto-patrol
# │ 誰能用：系統管理員（看上面的 @role_required）
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、系統設定（SystemSetting）
# │ 主要規則在：app/services/agent_scheduler.py 的 set_interval()、app/services/agent_scheduler.py 的 status()、app/services/audit_service.py 的 record()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 A-07 升學管道與簡章 Agent｜程式（送出動作）
@admin_bp.post("/admin/agent/auto-patrol")
@role_required("admin")
def agent_auto_patrol():
    """11-27：定期自動巡查的間隔（每季、每半年、每年或關閉）。"""
    back = "admin.agent_org_page" if request.form.get("back") == "org" else "admin.agent_home"     # 從哪一頁按的就回哪一頁
    try:
        agent_scheduler.set_interval(request.form.get("days", type=int), get_current_user())
    except ValueError as error:
        # 處理完跳到「升學管道與簡章 Agent」（A-07）
        return redirect(url_for(back, error=str(error)))
    audit_service.record(get_current_user(), "agent.auto_patrol_interval", detail={"days": request.form.get("days")})
    # 到這一行才真的存進資料庫（前面都只是準備）
    db.session.commit()
    # 處理完跳到「升學管道與簡章 Agent」（A-07）
    return redirect(url_for(back, message=f"定期自動巡查改成{agent_scheduler.status()['label']}。"))


# ---------- 資管科最新活動 Agent（2026-11-30 使用者：首頁最新活動要能管理、做成排程） ----------

# ┌ 資管科最新活動 Agent
# │ 這是什麼：使用者打開就會看到的頁面
# │ 網址：GET /admin/im-news
# │ 誰能用：系統管理員（看上面的 @role_required）
# │ 畫面檔：app/templates/admin_im_news.html
# │ 讀寫的資料表：系統設定（SystemSetting）
# │ 主要規則在：app/services/im_news.py 的 admin_items()、app/services/im_news.py 的 last_attempt()、app/services/im_news.py 的 schedule_status()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/admin_im_news.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 A-08 資管科最新活動 Agent｜程式
@admin_bp.get("/admin/im-news")
@role_required("admin")
def im_news_page():
    from app.services import im_news
    items = im_news.admin_items()
    # 顯示畫面：app/templates/admin_im_news.html
    return render_template(
        "admin_im_news.html",
        user=get_current_user(),
        schedule=im_news.schedule_status(),
        attempt=im_news.last_attempt(),
        items=items,
        hidden_count=sum(1 for item in items if item["hidden"]),
        official=im_news.OFFICIAL_LIST,
        message=request.args.get("message"),
        error=request.args.get("error"),
    )


# ┌ 送出動作：按下「重新整理」類按鈕後的處理（屬於「資管科最新活動 Agent」頁面上的按鈕或表單；函式名 im_news_refresh）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /admin/im-news/refresh
# │ 誰能用：系統管理員（看上面的 @role_required）
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、系統設定（SystemSetting）
# │ 主要規則在：app/services/audit_service.py 的 record()、app/services/im_news.py 的 _record_attempt()、app/services/im_news.py 的 last_attempt()、app/services/im_news.py 的 refresh()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 A-08 資管科最新活動 Agent｜程式（送出動作）
@admin_bp.post("/admin/im-news/refresh")
@role_required("admin")
def im_news_refresh():
    from app.services import im_news
    try:
        ok = im_news.refresh()
    except Exception as exc:  # 官網格式改變等非連線錯誤也要讓管理員看到
        im_news._record_attempt(False, error=f"抓取時發生錯誤：{exc}")
        ok = False
    audit_service.record(get_current_user(), "im_news.refresh", detail={"ok": ok})
    # 到這一行才真的存進資料庫（前面都只是準備）
    db.session.commit()
    if ok:
        # 處理完跳到「資管科最新活動 Agent」（A-08）
        return redirect(url_for("admin.im_news_page", message=f"已更新，抓到 {im_news.last_attempt()['count']} 則。"))
    # 處理完跳到「資管科最新活動 Agent」（A-08）
    return redirect(url_for("admin.im_news_page", error="這次沒有抓到消息，首頁沿用上一次的內容。可以稍後再試。"))


# ┌ 送出動作：處理頁面送出的資料（屬於「資管科最新活動 Agent」頁面上的按鈕或表單；函式名 im_news_interval）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /admin/im-news/interval
# │ 誰能用：系統管理員（看上面的 @role_required）
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、系統設定（SystemSetting）
# │ 主要規則在：app/services/audit_service.py 的 record()、app/services/im_news.py 的 schedule_status()、app/services/im_news.py 的 set_interval()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 A-08 資管科最新活動 Agent｜程式（送出動作）
@admin_bp.post("/admin/im-news/interval")
@role_required("admin")
def im_news_interval():
    from app.services import im_news
    try:
        im_news.set_interval(request.form.get("hours", type=int), get_current_user())
    except ValueError as error:
        # 處理完跳到「資管科最新活動 Agent」（A-08）
        return redirect(url_for("admin.im_news_page", error=str(error)))
    audit_service.record(get_current_user(), "im_news.interval", detail={"hours": request.form.get("hours")})
    # 到這一行才真的存進資料庫（前面都只是準備）
    db.session.commit()
    # 處理完跳到「資管科最新活動 Agent」（A-08）
    return redirect(url_for("admin.im_news_page", message=f"自動更新改成{im_news.schedule_status()['label']}。"))


# ┌ 送出動作：處理頁面送出的資料（屬於「資管科最新活動 Agent」頁面上的按鈕或表單；函式名 im_news_hide）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /admin/im-news/<int:item_id>/hide
# │ 誰能用：系統管理員（看上面的 @role_required）
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、系統設定（SystemSetting）
# │ 主要規則在：app/services/audit_service.py 的 record()、app/services/im_news.py 的 set_hidden()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 A-08 資管科最新活動 Agent｜程式（送出動作）
@admin_bp.post("/admin/im-news/<int:item_id>/hide")
@role_required("admin")
def im_news_hide(item_id):
    from app.services import im_news
    hidden = request.form.get("hidden") == "1"
    try:
        im_news.set_hidden(item_id, hidden, get_current_user())
    except ValueError as error:
        # 處理完跳到「資管科最新活動 Agent」（A-08）
        return redirect(url_for("admin.im_news_page", error=str(error)))
    audit_service.record(get_current_user(), "im_news.hide", detail={"id": item_id, "hidden": hidden})
    # 到這一行才真的存進資料庫（前面都只是準備）
    db.session.commit()
    text = "已設成不在首頁顯示。" if hidden else "已恢復在首頁顯示。"
    # 處理完跳到「資管科最新活動 Agent」（A-08）
    return redirect(url_for("admin.im_news_page", message=text, _anchor="news-list"))


# ┌ 送出動作：候選日程整組核准（取代目前的日程）或退回。（屬於「升學管道與簡章 Agent」頁面上的按鈕或表單；函式名 agent_schedule_decide）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /admin/agent/schedule/<channel>/<int:year>/<decision>
# │ 誰能用：系統管理員（看上面的 @role_required）
# │ 讀寫的資料表：招生時程（AdmissionScheduleEvent）、公告（Announcement）、操作稽核紀錄（AuditLog）
# │ 主要規則在：app/services/announcement_service.py 的 draft_from_schedule()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 A-07 升學管道與簡章 Agent｜程式（送出動作）
@admin_bp.post("/admin/agent/schedule/<channel>/<int:year>/<decision>")
@role_required("admin")
def agent_schedule_decide(channel, year, decision):
    """候選日程整組核准（取代目前的日程）或退回。"""
    from app.models import AdmissionScheduleEvent
    if decision not in ("approve", "reject"):
        # 找不到這筆資料，顯示「找不到」（404）
        abort(404)
    candidates = AdmissionScheduleEvent.query.filter_by(channel=channel, admission_year=year, status="candidate").all()
    if not candidates:
        abort(404)
    actor, now = get_current_user(), datetime.now(timezone.utc)
    if decision == "approve":
        retired = AdmissionScheduleEvent.query.filter_by(channel=channel, admission_year=year, status="published").all()
        for event in retired:
            event.status = "retired"
    for event in candidates:
        event.status = "published" if decision == "approve" else "rejected"
        event.reviewed_by, event.reviewed_at = actor.id, now
    db.session.add(AuditLog(user_id=actor.id, action=f"admission_schedule.{decision}", target_type="admission_schedule",
                            target_id=year, detail_json={"channel": channel, "year": year, "count": len(candidates)}))
    # 到這一行才真的存進資料庫（前面都只是準備）
    db.session.commit()
    if decision == "approve":
        # UC-25：核准後直接打開系統擬好的二技公告草稿，管理員改字後發布
        from app.services.announcement_service import draft_from_schedule
        draft = draft_from_schedule(channel, year, actor)
        message = (f"{year} 學年度：已核准，升學時程頁改用這一組日程（{len(candidates)} 項）。"
                   "公告草稿已擬好，確認內容後按「發布」。")
        # 處理完跳到「修改公告（管理員）」（A-33）
        from app.services import once_message
        once_message.put(message)  # 12-28 F-22：公告頁的訊息不再從網址讀
        return redirect(url_for("announcement.admin_edit", announcement_id=draft.id))
    text = "已退回這一組候選日程"
    # 處理完跳到「升學管道與簡章 Agent」（A-07）
    return redirect(url_for("admin.agent_home", message=f"{year} 學年度：{text}（{len(candidates)} 項）。"))


# ┌ 送出動作：處理頁面送出的資料（屬於「升學管道與簡章 Agent」頁面上的按鈕或表單；函式名 agent_extract）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /admin/agent/changes/<int:change_id>/extract
# │ 誰能用：系統管理員（看上面的 @role_required）
# │ 讀寫的資料表：報考資格規則（AdmissionEligibilityRule）、招生規則版本（AdmissionProgram）、招生規則項目（AdmissionRequirementItem）、招生時程（AdmissionScheduleEvent）、AI 代理工作（AgentTask）、公開資料來源（PublicSource）、公開來源變更（PublicSourceChange）、公開來源檢查快照（PublicSourceSnapshot）、系統設定（SystemSetting）
# │ 主要規則在：app/services/admission_agent_service.py 的 extract_programs()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 A-07 升學管道與簡章 Agent｜程式（送出動作）
@admin_bp.post("/admin/agent/changes/<int:change_id>/extract")
@role_required("admin")
def agent_extract(change_id):
    change = db.session.get(PublicSourceChange, change_id)
    if not change:
        # 找不到這筆資料，顯示「找不到」（404）
        abort(404)
    task = agent.extract_programs(change, get_current_user())
    if task.status != "succeeded":
        # 處理完跳到「升學管道與簡章 Agent」（A-07）
        return redirect(url_for("admin.agent_home", error=task.error_message))
    created = task.result_json["created"]
    if not created:
        # 處理完跳到「升學管道與簡章 Agent」（A-07）
        return redirect(url_for("admin.agent_home", message="沒有新的校系（可能已擷取過，或沒有符合關鍵字的科系）"))
    # 處理完跳到「二技升學校系」（A-06）
    return redirect(url_for("admin.programs", message=f"Agent 建立了 {len(created)} 個候選校系，請核對加權與對應後再核准"))


# ---------- 導師班級 ----------

# ---------- 修業科目表代理（11-09）：抓 PDF、程式解析、管理員確認才生效 ----------

# ┌ 修業科目表
# │ 這是什麼：使用者打開就會看到的頁面
# │ 網址：GET /admin/curriculum
# │ 誰能用：系統管理員（看上面的 @role_required）
# │ 畫面檔：app/templates/admin_curriculum.html
# │ 讀寫的資料表：課程規劃版本（CurriculumVersion）
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/admin_curriculum.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 A-09 修業科目表｜程式
@admin_bp.get("/admin/curriculum")
@role_required("admin")
def curriculum_home():
    from app.models import CurriculumVersion
    from app.services import curriculum_agent_service as curriculum
    versions = (CurriculumVersion.query
                .order_by(CurriculumVersion.admission_year.desc(), CurriculumVersion.id.desc()).all())
    pending = [v for v in versions if v.status in ("candidate", "check_failed")]
    published = {v.admission_year: v for v in versions if v.status == "published"}
    # 12-28 大測試 A-18：成功／失敗的提示改成只顯示一次（原本放在網址參數，重新整理還在，改網址也能塞字）
    notice = page_notice.take("admin_curriculum")
    # 顯示畫面：app/templates/admin_curriculum.html
    return render_template("admin_curriculum.html", user=get_current_user(), pending=pending, published=published,
                           history=[v for v in versions if v.status in ("superseded", "rejected")][:20],
                           index_url=upkeep_values.url("curriculum-index"), min_year=curriculum.MIN_YEAR,
                           message=notice.get("message"), error=notice.get("error"),
                           builtin_rules=_builtin_credit_rules(published))


def _builtin_credit_rules(published):
    """還沒有確認過的版本時，畢業門檻用的內建學分規則（2026-11-26 走查：原本頁面只寫一句話，看不到實際在用的數字）。"""
    from app.services.graduation_check_service import CREDIT_RULES
    return {year: rule for year, rule in CREDIT_RULES.items() if year not in published}


# ┌ 送出動作：處理頁面送出的資料（屬於「修業科目表」頁面上的按鈕或表單；函式名 curriculum_check）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /admin/curriculum/check
# │ 誰能用：系統管理員（看上面的 @role_required）
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、課程規劃科目（CurriculumCourse）、課程規劃版本（CurriculumVersion）
# │ 主要規則在：app/services/curriculum_agent_service.py 的 check_updates()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 A-09 修業科目表｜程式（送出動作）
@admin_bp.post("/admin/curriculum/check")
@role_required("admin")
def curriculum_check():
    from app.services import curriculum_agent_service as curriculum
    try:
        outcome = curriculum.check_updates(get_current_user())
    except Exception as exc:  # 網站連不上等
        db.session.rollback()
        # 處理完跳到「修業科目表」（A-09）
        page_notice.put("admin_curriculum", error=f"抓取失敗：{str(exc)[:120]}")  # 12-28 A-18：提示不放網址
        return redirect(url_for("admin.curriculum_home"))
    parts = [f"新的候選版本 {len(outcome['created'])} 份", f"沒有變動 {len(outcome['unchanged'])} 份"]
    if outcome["failed"]:
        parts.append(f"檢查不通過 {len(outcome['failed'])} 份")
    if outcome["errors"]:
        parts.append(f"下載或讀取失敗 {len(outcome['errors'])} 份")
    # 處理完跳到「修業科目表」（A-09）
    page_notice.put("admin_curriculum", message="、".join(parts) + "。")
    return redirect(url_for("admin.curriculum_home"))


# ┌ 送出動作：處理頁面送出的資料（屬於「修業科目表」頁面上的按鈕或表單；函式名 curriculum_decide）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /admin/curriculum/<int:version_id>/<decision>
# │ 誰能用：系統管理員（看上面的 @role_required）
# │ 讀寫的資料表：課程規劃版本（CurriculumVersion）
# │ 現場要改的話：
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 A-09 修業科目表｜程式（送出動作）
@admin_bp.post("/admin/curriculum/<int:version_id>/<decision>")
@role_required("admin")
def curriculum_decide(version_id, decision):
    from app.models import CurriculumVersion
    from app.services import curriculum_agent_service as curriculum
    version = db.session.get(CurriculumVersion, version_id)
    if version is None or decision not in ("publish", "reject"):
        # 找不到這筆資料，顯示「找不到」（404）
        abort(404)
    try:
        (curriculum.publish if decision == "publish" else curriculum.reject)(version, get_current_user())
    except curriculum.CurriculumError as exc:
        db.session.rollback()
        # 處理完跳到「修業科目表」（A-09）
        page_notice.put("admin_curriculum", error=str(exc))
        return redirect(url_for("admin.curriculum_home"))
    # 到這一行才真的存進資料庫（前面都只是準備）
    db.session.commit()
    done = "已確認，畢業門檻改用這一版" if decision == "publish" else "已設為不採用"
    # 處理完跳到「修業科目表」（A-09）
    page_notice.put("admin_curriculum", message=f"{version.admission_year} 學年度：{done}。")
    return redirect(url_for("admin.curriculum_home"))


# ┌ 導師班級
# │ 這是什麼：使用者打開就會看到的頁面
# │ 網址：POST /admin/classes；GET /admin/classes
# │ 誰能用：系統管理員（看上面的 @role_required）
# │ 畫面檔：app/templates/admin_classes.html
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、導師班級關係（ClassAdvisor）、學生基本資料（StudentProfile）、使用者帳號（User）、使用者身分組（UserIdentity）
# │ 主要規則在：app/services/class_assignment_service.py 的 add()、app/services/class_assignment_service.py 的 page_data()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/admin_classes.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 A-10 導師班級｜程式
@admin_bp.get("/admin/classes")
@admin_bp.post("/admin/classes")
@role_required("admin")
def classes():
    error = None
    if request.method == "POST":
        try:
            class_assignment_service.add(get_current_user(), request.form.get("teacher_id", type=int),
                                         request.form.get("class_name"), request.form.get("school_year", type=int))
            # 處理完跳到「導師班級」（A-10）
            return redirect(url_for("admin.classes"))
        except class_assignment_service.AssignmentError as exc:
            error = str(exc)
    return render_template(
        "admin_classes.html",
        user=get_current_user(),
        error=error,
        form_action=url_for("admin.classes"),
        delete_endpoint="admin.class_delete",
        student_class_action=url_for("admin.class_student"),
        **class_assignment_service.page_data(),
    ), (400 if error else 200)


# 功能 A-10 導師班級｜程式（送出動作）
@admin_bp.post("/admin/classes/student-class")
@role_required("admin")
def class_student():
    """12-02：把一位還沒有班級的學生排進現有的班級（和科主任頁共用 class_assignment_service.set_student_class）。"""
    try:
        student, teachers = class_assignment_service.set_student_class(
            get_current_user(), request.form.get("student_id", type=int), request.form.get("class_name"))
    except class_assignment_service.AssignmentError as exc:
        flash(str(exc), "warning")
        return redirect(url_for("admin.classes"))
    class_name = student.student_profile.class_name
    if teachers:
        flash(f"已把 {student.display_name} 排進「{class_name}」，導師 {'、'.join(teachers)} 現在看得到他。")
    else:
        flash(f"已把 {student.display_name} 排進「{class_name}」。這個班本學年度還沒有導師，請在上面指派。", "warning")
    return redirect(url_for("admin.classes"))


# ┌ 送出動作：按下「刪除」類按鈕後的處理（屬於「導師班級」頁面上的按鈕或表單；函式名 class_delete）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /admin/classes/<int:advisor_id>/delete
# │ 誰能用：系統管理員（看上面的 @role_required）
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、導師班級關係（ClassAdvisor）
# │ 主要規則在：app/services/class_assignment_service.py 的 remove()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 A-10 導師班級｜程式（送出動作）
@admin_bp.post("/admin/classes/<int:advisor_id>/delete")
@role_required("admin")
def class_delete(advisor_id):
    class_assignment_service.remove(get_current_user(), advisor_id)
    # 處理完跳到「導師班級」（A-10）
    return redirect(url_for("admin.classes"))


# ┌ AI 設定
# │ 這是什麼：使用者打開就會看到的頁面；選要用哪幾家 AI、模型、先後順序（11-11 使用者決定）。金鑰只放 .env，這裡只顯示有沒有設定。
# │ 網址：POST /admin/ai；GET /admin/ai
# │ 誰能用：系統管理員（看上面的 @role_required）
# │ 畫面檔：app/templates/admin_ai.html
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、系統設定（SystemSetting）
# │ 主要規則在：app/services/ai_gateway.py 的 save()、app/services/ai_gateway.py 的 status()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/admin_ai.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 A-11 AI 設定｜程式
@admin_bp.get("/admin/ai")
@admin_bp.post("/admin/ai")
@role_required("admin")
def ai_settings_page():
    """選要用哪幾家 AI、模型、先後順序（11-11 使用者決定）。金鑰只放 .env，這裡只顯示有沒有設定。"""
    from app.services import ai_gateway
    message = None
    if request.method == "POST":
        rows = []
        for name in ai_gateway.PROVIDERS:
            if request.form.get(f"enabled_{name}"):
                rows.append((request.form.get(f"order_{name}", type=int) or 99, name))
        if not rows:
            # 12-02：全部取消勾選原本照存，畫面還說「之後會照這個順序」；至少要留一家，要停用 AI 請到功能開關
            return render_template("admin_ai.html", user=get_current_user(), providers=ai_gateway.status(),
                                   message="沒有儲存：至少要勾選一家 AI。要暫停 AI 功能，請到「AI 總覽」逐項關閉。"), 400
        ai_gateway.save(get_current_user(), [name for _order, name in sorted(rows)],
                        {name: request.form.get(f"model_{name}", "") for name in ai_gateway.PROVIDERS})
        message = "已儲存。之後呼叫 AI 會照這個順序，前一家不能用就自動換下一家。"
    # 顯示畫面：app/templates/admin_ai.html
    return render_template("admin_ai.html", user=get_current_user(), providers=ai_gateway.status(), message=message)


# ┌ 送出動作：「檢查連線（不花額度）」：只查模型資訊與模型清單，不產生內容（11-30 使用者：報告當天切換後確認用）。（屬於「AI 設定」頁面上的按鈕或表單；函式名 ai_settings_check）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /admin/ai/check
# │ 誰能用：系統管理員（看上面的 @role_required）
# │ 畫面檔：app/templates/admin_ai.html
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、系統設定（SystemSetting）
# │ 主要規則在：app/services/ai_gateway.py 的 check_connections()、app/services/ai_gateway.py 的 status()、app/services/audit_service.py 的 record()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/admin_ai.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 A-11 AI 設定｜程式（送出動作）
@admin_bp.post("/admin/ai/check")
@role_required("admin")
def ai_settings_check():
    """「檢查連線（不花額度）」：只查模型資訊與模型清單，不產生內容（11-30 使用者：報告當天切換後確認用）。"""
    from app.services import ai_gateway, audit_service
    checks = ai_gateway.check_connections()
    audit_service.record(get_current_user(), "ai.check", detail={row["name"]: row["ok"] for row in checks}, commit=True)
    # 顯示畫面：app/templates/admin_ai.html
    return render_template("admin_ai.html", user=get_current_user(), providers=ai_gateway.status(), checks=checks)


# ┌ 功能開關
# │ 這是什麼：使用者打開就會看到的頁面；功能開關（2026-11-25 使用者決定）：雙重驗證等功能由管理員在這裡打開或關閉。
# │ 網址：POST /admin/feature-switches；GET /admin/feature-switches
# │ 誰能用：系統管理員（看上面的 @role_required）
# │ 畫面檔：app/templates/admin_feature_switches.html
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、系統設定（SystemSetting）
# │ 主要規則在：app/services/feature_switches.py 的 save()、app/services/feature_switches.py 的 status()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/admin_feature_switches.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 A-12 功能開關｜程式
@admin_bp.get("/admin/feature-switches")
@admin_bp.post("/admin/feature-switches")
@role_required("admin")
def feature_switches_page():
    """功能開關（2026-11-25 使用者決定）：雙重驗證等功能由管理員在這裡打開或關閉。
    電子獎狀 2026-12-27 整個拿掉：舊網址 /admin/e-certificate 不再提供，表單沒有帶 feature 就當作格式不對。"""
    from app.services import feature_switches

    if request.method == "POST":
        name = request.form.get("feature")
        if name not in feature_switches.SWITCHES:
            # 送來的資料格式不對，顯示錯誤（400）
            abort(400)
        feature_switches.save(name, request.form.get("enabled") == "1", get_current_user())
        # 到這一行才真的存進資料庫（前面都只是準備）
        db.session.commit()
        # 處理完跳到「功能開關」（A-12）
        return redirect(url_for("admin.feature_switches_page", saved=name))
    return _render_feature_switches(saved=request.args.get("saved"))


def _render_feature_switches(status=200, **context):
    from app.services import feature_switches
    return render_template("admin_feature_switches.html", user=get_current_user(),
                           switches=feature_switches.status(), **context), status


# ┌ OCR 辨識設定
# │ 這是什麼：使用者打開就會看到的頁面；切換 OCR 用 CPU 或顯示卡（DirectML）辨識；設定存在資料庫，切換後不用重開網站。
# │ 網址：POST /admin/ocr；GET /admin/ocr
# │ 誰能用：系統管理員（看上面的 @role_required）
# │ 畫面檔：app/templates/admin_ocr.html
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、系統設定（SystemSetting）
# │ 主要規則在：app/services/ocr_settings.py 的 current_device()、app/services/ocr_settings.py 的 directml_available()、app/services/ocr_settings.py 的 save_device()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/admin_ocr.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 A-14 OCR 辨識設定｜程式
@admin_bp.get("/admin/ocr")
@admin_bp.post("/admin/ocr")
@role_required("admin")
def ocr_settings_page():
    """切換 OCR 用 CPU 或顯示卡（DirectML）辨識；設定存在資料庫，切換後不用重開網站。"""
    from app.services import ocr_settings

    error = None
    if request.method == "POST":
        try:
            ocr_settings.save_device(request.form.get("device", ""),
                                     request.form.get("dml_device_id", type=int, default=-1),
                                     get_current_user())
            # 處理完跳到「OCR 辨識設定」（A-14）
            return redirect(url_for("admin.ocr_settings_page", saved=1))
        except ValueError as exc:
            error = str(exc)
    device, dml_device_id = ocr_settings.current_device()
    return render_template(
        "admin_ocr.html",
        user=get_current_user(),
        device=device,
        dml_device_id=dml_device_id,
        device_labels=ocr_settings.DEVICE_LABELS,
        gpu_available=ocr_settings.directml_available(),
        provider=current_app.config.get("DOCUMENT_ANALYSIS_PROVIDER"),
        error=error,
    ), (400 if error else 200)


# ┌ 改回全部角色
# │ 這是什麼：使用者打開就會看到的頁面；操作紀錄（規格 M11）：預設最近 7 天、每頁 30 筆，可依期間、動作、角色篩選。只顯示角色與使用者編號，不顯示姓名與學號。
# │ 網址：GET /admin/audit-logs
# │ 誰能用：系統管理員（看上面的 @role_required）
# │ 畫面檔：app/templates/admin_audit_logs.html
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、使用者帳號（User）
# │ 主要規則在：app/services/audit_service.py 的 label()、app/services/filter_guard.py 的 reconcile()、app/services/paging.py 的 paginate()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/admin_audit_logs.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 A-15 改回全部角色｜程式
@admin_bp.get("/admin/audit-logs")
@role_required("admin")
def audit_logs():
    """操作紀錄（規格 M11）：預設最近 7 天、每頁 30 筆，可依期間、動作、角色篩選。只顯示角色與使用者編號，不顯示姓名與學號。

    2026-11-30 走查 W03：原本一次列 200 筆，手機要捲 99 屏；改成分頁，件數與篩選都只算所選期間。
    """
    from datetime import timedelta

    from sqlalchemy import func

    from app.services import audit_service, paging

    from app.services import filter_guard

    action = request.args.get("action", "").strip()
    role = request.args.get("role", "").strip()
    if role not in ("student", "teacher", "staff", "admin", "system"):
        role = ""
    days = request.args.get("days", type=int)
    days = days if days in AUDIT_PERIODS else AUDIT_DEFAULT_DAYS
    now_utc = datetime.now(timezone.utc).replace(tzinfo=None)  # 資料庫存的是不帶時區的 UTC 時間

    def _period(value):
        return [AuditLog.created_at >= now_utc - timedelta(days=value)] if value else []

    def _by_role(query):
        if role == "system":
            return query.filter(AuditLog.user_id.is_(None))
        if role:
            return query.join(User, User.id == AuditLog.user_id).filter(User.role == role)
        return query

    # 12-02 篩選連動：「動作」只列所選期間、角色裡真的有的；每個動作記下在哪些期間有（data-p-days），
    # 換期間時瀏覽器端 filter-cascade.js 會藏掉不成立的動作。網址帶了這段期間沒有的動作就改回全部並說明。
    action_periods = {}
    for value in AUDIT_PERIODS:
        for (code,) in _by_role(db.session.query(AuditLog.action).filter(*_period(value))).distinct():
            action_periods.setdefault(code, []).append(str(value))
    asked = action
    action, note = filter_guard.reconcile(
        action, {code for code, periods in action_periods.items() if str(days) in periods}, label="動作",
        parent_text="的".join(part for part in (AUDIT_PERIODS[days], AUDIT_ROLE_NAMES.get(role, "")) if part))
    if note:  # 說明裡用中文動作名稱；沒登記中文名稱的不點名，免得秀出程式代碼
        named = audit_service.ACTION_LABELS.get(asked)
        # 畫面上方跳出的提示訊息：要改字就改引號裡的中文
        flash(note.replace(f"「{asked}」", f"「{named}」") if named else
              note.replace(f"「{asked}」不在", "選的動作不在"), "warning")
    conditions = _period(days)
    if action:
        conditions.append(AuditLog.action == action)
    base = AuditLog.query.filter(*conditions)
    # 角色件數依「期間、動作」條件計算；沒有對應使用者的紀錄算「系統」
    counts = {"system": 0}
    for row_role, total in (db.session.query(User.role, func.count(AuditLog.id))
                            .select_from(AuditLog).outerjoin(User, User.id == AuditLog.user_id)
                            .filter(*conditions)
                            .group_by(User.role).all()):
        counts["system" if row_role is None else row_role] = total
    query = _by_role(base)
    paged = paging.paginate(query.order_by(AuditLog.created_at.desc(), AuditLog.id.desc()), request.args.get("page"))
    params = {key: value for key, value in (("action", action), ("role", role)) if value}
    if days != AUDIT_DEFAULT_DAYS:
        params["days"] = days
    # 篩完 0 筆：說清楚是哪個條件造成、怎麼放寬
    empty = None
    if not paged["items"]:
        everyone = sum(counts.values())
        if role and everyone:
            keep = {key: value for key, value in params.items() if key != "role"}
            empty = (f"{AUDIT_ROLE_NAMES[role]}在{AUDIT_PERIODS[days]}沒有{('「' + audit_service.label(action) + '」') if action else '操作'}紀錄",
                     f"全部角色共有 {everyone} 筆。", ("改回全部角色", url_for("admin.audit_logs", **keep)))
        elif days:
            empty = (f"{AUDIT_PERIODS[days]}沒有{'這個角色的' if role else ''}操作紀錄", "期間改成「全部」看更早的紀錄。",
                     ("看全部期間", url_for("admin.audit_logs", days=0, role=role or None)))
    # 顯示畫面：app/templates/admin_audit_logs.html
    return render_template(
        "admin_audit_logs.html",
        user=get_current_user(),
        logs=paged["items"],
        paged=paged,
        pager_params=params,
        action=action,
        role=role,
        days=days,
        periods=AUDIT_PERIODS,
        default_days=AUDIT_DEFAULT_DAYS,
        role_counts=counts,
        actions=sorted(set(action_periods) | ({action} if action else set()),
                       key=lambda code: (audit_service.label(code), code)),
        action_periods=action_periods,
        empty=empty,
        label=audit_service.label,
        target_labels=AUDIT_TARGET_LABELS,
    )


# 操作紀錄的期間選項（天數；0＝全部）。預設最近 7 天（2026-11-30 走查 W03）
AUDIT_PERIODS = {7: "最近 7 天", 30: "最近 30 天", 0: "全部"}
AUDIT_DEFAULT_DAYS = 7
AUDIT_ROLE_NAMES = {"student": "學生", "teacher": "導師", "staff": "科辦", "admin": "管理者", "system": "系統"}


# 操作紀錄「對象」欄原本直接顯示程式代碼（package_review #1），管理員看不懂（2026-11-26 走查）
AUDIT_TARGET_LABELS = {
    "admission_program": "校系", "learning_profile_output": "成績單或證照辨識", "source_document": "上傳檔",
    "student_calendar_event": "個人行程", "award_certificate": "電子獎狀", "form_item": "表單",
    "portfolio_evidence": "佐證", "transfer_plan": "轉科轉學案件", "autobiography_suggestion": "自傳修改建議",
    "school": "學校", "portfolio": "經歷", "curriculum_version": "修業科目表版本", "form_category": "表單分類",
    "notification": "通知", "autobiography_comment": "自傳註解", "system_setting": "系統設定",
    "class_advisor": "導師班級", "attendance_summary": "缺曠合計", "autobiography_image": "自傳圖片",
    "graduation_case": "畢業門檻案件", "package_review": "備審送審", "term_review": "學期回顧",
    "autobiography": "自傳", "submission": "送審",
}
