"""學期回顧草稿頁：導師看自己班（/teacher/term-review），科主任看全科（/staff/term-review）。"""

# 【這個檔案有哪些功能】報告時在 Antigravity 按 Ctrl+Shift+F 搜尋編號（例如 S-06）就能找到畫面、程式、資料表三層。
#   F-28 學期回顧（科辦）（/staff/term-review）
#   T-23 學期回顧（/teacher/term-review）
# 每個函式上方都有「┌ … 現場要改的話」說明：先看那段，再照著改。
from flask import Blueprint, abort, flash, redirect, render_template, request, url_for

from app.extensions import db
from app.models import TermReview
from app.routes.main import get_current_user, role_required
from app.services import staff_roles, term_review_service as service

term_review_bp = Blueprint("term_review", __name__)


def _viewer():
    user = get_current_user()
    if user.role == "staff" and not staff_roles.is_chief(user):
        abort(403)  # 科助與其他行政人員不產生學期回顧
    return user


def _home(user, **values):
    return url_for("term_review.teacher_page" if user.role == "teacher" else "term_review.chief_page", **values)


def _current_draft(user):
    """同範圍、本學期最新的一份草稿；沒有就回傳 None（12-28 走查 T-08：連按產生不要再多出一模一樣的草稿）。"""
    scope = service.scope_for(user)
    label = service.term_label(service.check.check_today())
    return (TermReview.query.filter_by(scope_key=scope["key"], term_label=label)
            .order_by(TermReview.created_at.desc(), TermReview.id.desc()).first())


def _page(user):
    reviews = service.reviews_for(user)
    selected = None
    wanted = request.args.get("id", type=int)
    if wanted:
        selected = next((r for r in reviews if r.id == wanted), None)
    selected = selected or (reviews[0] if reviews else None)
    scope = service.scope_for(user)
    return render_template("term_review.html", user=user, scope=scope, review=selected, history=reviews,
                           owners=service.owner_choices(user), labels=service.LABELS, tw=service.tw_time,
                           min_ai=service.MIN_AI_GROUP, current_draft=_current_draft(user),
                           generate_url=url_for("term_review.teacher_generate" if user.role == "teacher"
                                                else "term_review.chief_generate"),
                           nav_active="學期回顧")


# ┌ 學期回顧
# │ 這是什麼：使用者打開就會看到的頁面
# │ 網址：GET /teacher/term-review
# │ 誰能用：導師（看上面的 @role_required）
# │ 畫面檔：app/templates/term_review.html
# │ 讀寫的資料表：導師班級關係（ClassAdvisor）、學生基本資料（StudentProfile）、系統設定（SystemSetting）、學期回顧（TermReview）、使用者帳號（User）、使用者身分組（UserIdentity）
# │ 主要規則在：app/services/staff_roles.py 的 is_chief()、app/services/teacher_permissions.py 的 require()、app/services/term_review_service.py 的 owner_choices()、app/services/term_review_service.py 的 reviews_for()、app/services/term_review_service.py 的 scope_for()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/term_review.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 T-23 學期回顧｜程式
@term_review_bp.get("/teacher/term-review")
@role_required("teacher")
def teacher_page():
    from app.services import teacher_permissions
    teacher_permissions.require(get_current_user(), "term_review")
    return _page(_viewer())


# ┌ 學期回顧（科辦）
# │ 這是什麼：使用者打開就會看到的頁面
# │ 網址：GET /staff/term-review
# │ 誰能用：科辦教職員（看上面的 @role_required）
# │ 畫面檔：app/templates/term_review.html
# │ 讀寫的資料表：導師班級關係（ClassAdvisor）、學生基本資料（StudentProfile）、學期回顧（TermReview）、使用者帳號（User）、使用者身分組（UserIdentity）
# │ 主要規則在：app/services/staff_roles.py 的 is_chief()、app/services/term_review_service.py 的 owner_choices()、app/services/term_review_service.py 的 reviews_for()、app/services/term_review_service.py 的 scope_for()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/term_review.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 F-28 學期回顧（科辦）｜程式
@term_review_bp.get("/staff/term-review")
@role_required("staff")
def chief_page():
    return _page(_viewer())


def _generate():
    user = _viewer()
    # 12-28 走查 T-08：本學期已經有草稿時，直接打開那一份；頁面上按「重新產生」（先問過）才真的再產生一份
    existing = _current_draft(user)
    if existing and request.form.get("regenerate") != "1":
        flash("本學期已經有回顧草稿，已打開現有那一份。要用最新數字重做，請按「重新產生本學期回顧草稿」。")
        return redirect(_home(user, id=existing.id))
    review = service.generate(user)
    flash("已產生學期回顧草稿（規則產生）。" if review.mode == "rule" else "已產生學期回顧草稿（AI 輔助）。")
    return redirect(_home(user, id=review.id))


# ┌ 送出動作：按下「產生」類按鈕後的處理（屬於「學期回顧」頁面上的按鈕或表單；函式名 teacher_generate）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /teacher/term-review/generate
# │ 誰能用：導師（看上面的 @role_required）
# │ 讀寫的資料表：招生規則版本（AdmissionProgram）、缺曠學期合計（AttendanceSummary）、操作稽核紀錄（AuditLog）、導師班級關係（ClassAdvisor）、證照成果（CredentialRecord）、課程規劃版本（CurriculumVersion）、課程與成績紀錄（LearningCourseRecord）、備審審查紀錄（PackageReview）、原始文件（SourceDocument）、學生基本資料（StudentProfile）……
# │ 主要規則在：app/services/staff_roles.py 的 is_chief()、app/services/teacher_permissions.py 的 require()、app/services/term_review_service.py 的 generate()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 T-23 學期回顧｜程式（送出動作）
@term_review_bp.post("/teacher/term-review/generate")
@role_required("teacher")
def teacher_generate():
    from app.services import teacher_permissions
    teacher_permissions.require(get_current_user(), "term_review")
    return _generate()


# ┌ 送出動作：按下「產生」類按鈕後的處理（屬於「學期回顧（科辦）」頁面上的按鈕或表單；函式名 chief_generate）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /staff/term-review/generate
# │ 誰能用：科辦教職員（看上面的 @role_required）
# │ 讀寫的資料表：招生規則版本（AdmissionProgram）、缺曠學期合計（AttendanceSummary）、操作稽核紀錄（AuditLog）、導師班級關係（ClassAdvisor）、證照成果（CredentialRecord）、課程規劃版本（CurriculumVersion）、課程與成績紀錄（LearningCourseRecord）、備審審查紀錄（PackageReview）、原始文件（SourceDocument）、學生基本資料（StudentProfile）……
# │ 主要規則在：app/services/staff_roles.py 的 is_chief()、app/services/term_review_service.py 的 generate()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 F-28 學期回顧（科辦）｜程式（送出動作）
@term_review_bp.post("/staff/term-review/generate")
@role_required("staff")
def chief_generate():
    return _generate()


def _decide(suggestion_id):
    user = _viewer()
    action = request.form.get("action", "")
    review_id = None
    try:
        row = service.decide(user, suggestion_id, action, owner_id=request.form.get("owner_id", type=int),
                             due=service.parse_date(request.form.get("due")))
        review_id = row.review_id
        flash("已確認成立，負責人與期限已記下。" if action == "confirm" else "已標為不採用，紀錄保留。")
    except service.DecisionError as error:
        db.session.rollback()
        flash(str(error), "warning")
        from app.models import TermReviewSuggestion
        row = db.session.get(TermReviewSuggestion, suggestion_id)
        review_id = row.review_id if row else None
    except PermissionError:
        abort(403)
    return redirect(_home(user, id=review_id) + f"#s{suggestion_id}")


# ┌ 送出動作：處理頁面送出的資料（屬於「學期回顧」頁面上的按鈕或表單；函式名 teacher_decide）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /teacher/term-review/suggestions/<int:suggestion_id>
# │ 誰能用：導師（看上面的 @role_required）
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、導師班級關係（ClassAdvisor）、學生基本資料（StudentProfile）、系統設定（SystemSetting）、學期回顧建議（TermReviewSuggestion）、使用者帳號（User）、使用者身分組（UserIdentity）
# │ 主要規則在：app/services/staff_roles.py 的 is_chief()、app/services/teacher_permissions.py 的 require()、app/services/term_review_service.py 的 decide()、app/services/term_review_service.py 的 parse_date()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 T-23 學期回顧｜程式（送出動作）
@term_review_bp.post("/teacher/term-review/suggestions/<int:suggestion_id>")
@role_required("teacher")
def teacher_decide(suggestion_id):
    from app.services import teacher_permissions
    teacher_permissions.require(get_current_user(), "term_review")
    return _decide(suggestion_id)


# ┌ 送出動作：處理頁面送出的資料（屬於「學期回顧（科辦）」頁面上的按鈕或表單；函式名 chief_decide）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /staff/term-review/suggestions/<int:suggestion_id>
# │ 誰能用：科辦教職員（看上面的 @role_required）
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、導師班級關係（ClassAdvisor）、學生基本資料（StudentProfile）、系統設定（SystemSetting）、學期回顧建議（TermReviewSuggestion）、使用者帳號（User）、使用者身分組（UserIdentity）
# │ 主要規則在：app/services/staff_roles.py 的 is_chief()、app/services/term_review_service.py 的 decide()、app/services/term_review_service.py 的 parse_date()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 F-28 學期回顧（科辦）｜程式（送出動作）
@term_review_bp.post("/staff/term-review/suggestions/<int:suggestion_id>")
@role_required("staff")
def chief_decide(suggestion_id):
    return _decide(suggestion_id)
