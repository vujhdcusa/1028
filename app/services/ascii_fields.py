# 12-02 使用者：「只能輸入英文和數字的欄位都要做防呆，行事曆除外」。
# 帳號、學號、信箱、驗證碼、代碼、網址這幾種欄位，畫面上用 data-ascii="種類" 標記（前端小程式 app/static/js/ascii-fields.js
# 會即時清掉中文並說明原因）；這裡是伺服器端再檢查一次，不能只靠前端。
#
# 現場要改的話：
#   ・要多保護一個欄位 → 在下面 GUARDED 加一行「路由名稱: {欄位名稱: (種類, 畫面上的欄位名稱)}」，
#     畫面那一格也加 data-ascii="種類"；種類見 RULES。
#   ・行事曆、中文名稱、自傳、說明等本來就要打中文的欄位不要加進來。
import re
from urllib.parse import urlsplit

from flask import abort, flash, redirect, request, session

# 種類 → (整格要符合的規則, 錯誤說明)。一律用 re.ASCII：Python 的 \d、\w 預設也收全形數字與中文。
RULES = {
    "account": (re.compile(r"[A-Za-z0-9._@-]+", re.ASCII), "只能打英文字母、數字和 . _ @ -（學生請填學號），不能有中文、全形字或空白。"),
    "student-no": (re.compile(r"[0-9]+", re.ASCII), "只能打半形數字（例如 113534105），不能有中文、全形數字或空白。"),
    "email": (re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}", re.ASCII),
              "只能打英文字母、數字和 . _ % + - @，格式像 name@gmail.com，不能有中文或全形字。"),
    "email-local": (re.compile(r"[A-Za-z0-9._-]+", re.ASCII), "只能打英文字母、數字和 . _ -，不能有中文或全形字。"),
    "digits": (re.compile(r"[0-9]+", re.ASCII), "只能打半形數字，不能有中文、全形數字或空白。"),
    "code": (re.compile(r"[A-Za-z0-9 _-]+", re.ASCII), "只能打英文字母和數字，不能有中文或全形字。"),
    # 網址：只收半形可見字元（中文路徑請從瀏覽器網址列複製，會自動變成 %E4%B8… 編碼）
    "url": (re.compile(r"[\x21-\x7e]+", re.ASCII), "只能用半形英數字和符號，不能有中文、全形字或空白（從瀏覽器網址列複製貼上即可）。"),
}

# 路由名稱 → {欄位名稱: (種類, 畫面上的欄位名稱)}。只檢查有填的欄位；必填與其他格式由各路由原本的規則處理。
# 登入（main.login 等）、忘記密碼帳號、備用信箱、實習履歷信箱已經在各自的路由檢查並保留原畫面，所以不列在這裡。
GUARDED = {
    "password_reset.code_submit": {"code": ("digits", "驗證碼")},
    "two_factor.verify_page": {"code": ("code", "驗證碼")},
    "two_factor.setup_page": {"code": ("digits", "驗證碼")},
    "two_factor.account_enable": {"code": ("digits", "驗證碼")},
    "admin.create_student_account": {"student_no": ("student-no", "學號"), "school_email": ("email", "學校信箱")},
    "admin.create_staff_account": {"username": ("account", "帳號"), "school_email": ("email", "學校信箱")},
    "admin.bind_school_email": {"school_account": ("email-local", "學校信箱帳號"), "school_email": ("email", "學校信箱")},
    "admin.transfer_reviews": {"student_no": ("student-no", "學號"), "school_email": ("email", "學校信箱")},
    "admin.project_types": {"code": ("code", "代碼")},
    "admin.agent_add_source": {"url": ("url", "網址")},
    "admin.admission_eligibility_rule_update": {"source_url": ("url", "出處網址")},
    "admin_schools.school_update": {"website_url": ("url", "官網"), "admission_url": ("url", "招生網站")},
    "admin_schools.school_create": {"website_url": ("url", "官網"), "admission_url": ("url", "招生網站")},
    "admin_schools.department_save": {"url": ("url", "科系網址")},
    "forms.staff_update": {"source_url": ("url", "來源網址")},
    "forms.staff_publish": {"source_url": ("url", "來源網址")},
    "student.portfolio_list": {"external_url": ("url", "作品連結")},
    "student.portfolio_edit": {"external_url": ("url", "作品連結")},
    "student.evidence_upload": {"external_url": ("url", "連結網址")},
    "student.transfer_plans": {"brochure_url": ("url", "簡章網址")},
    "student.transfer_plan_update": {"brochure_url": ("url", "簡章網址")},
    "teacher.transfer_plan_update": {"brochure_url": ("url", "簡章網址")},
}

# 退回原頁時不帶回去的欄位（密碼、權杖、檔案不放進 session）
_SKIP_REFILL = ("csrf_token", "password", "new_password", "confirm_password", "current_password")


def is_valid(kind, value):
    """value 去掉前後空白後整格符合 kind 的規則才算對；空字串算對（必填由各路由處理）。"""
    text = (value or "").strip()
    return not text or bool(RULES[kind][0].fullmatch(text))


def problem(kind, value, label):
    """不合格回傳中文說明（例如「學號只能打半形數字…」），合格回傳 None。"""
    return None if is_valid(kind, value) else f"{label}{RULES[kind][1]}"


def _same_site_referrer():
    ref = request.referrer or ""
    try:
        parts = urlsplit(ref)
    except ValueError:
        return None
    return ref if parts.netloc == request.host and parts.scheme in ("http", "https") else None


def guard():
    """before_request：登記過的欄位不合格就擋下，用中文說明退回原頁，並把其他已填內容帶回去。"""
    if request.method != "POST":
        return None
    fields = GUARDED.get(request.endpoint or "")
    if not fields:
        return None
    problems, bad = [], set()
    for name, (kind, label) in fields.items():
        message = problem(kind, request.form.get(name, ""), label)
        if message:
            problems.append(message)
            bad.add(name)
    if not problems:
        return None
    message = " ".join(problems)
    back = _same_site_referrer()
    if not back:  # 沒有來源頁（例如程式直接送出）：直接回 400 與說明
        abort(400, description=message)
    values = {key: request.form.getlist(key) for key in request.form
              if key not in bad and key not in _SKIP_REFILL and "password" not in key}
    session["ascii_refill"] = {"action": request.path, "values": values, "bad": sorted(bad)}
    flash(message, "error")
    return redirect(back)


def init_app(app):
    app.before_request(guard)
    # 退回原頁時，畫面最下面放一段資料讓 ascii-fields.js 把其他已填的內容填回去（只用一次）
    app.context_processor(lambda: {"ascii_refill": lambda: session.pop("ascii_refill", None)})
