"""登入頁「忘記密碼？」：用信箱驗證碼自己重設（使用者 2026-12-02 定案）。規則見 app/services/password_reset.py。"""
from flask import Blueprint, redirect, render_template, request, url_for

from app.services import password_policy
from app.services import password_reset as reset

password_reset_bp = Blueprint("password_reset", __name__)

ERRORS = {
    reset.TOO_SOON: "剛剛才寄過，請等 {wait} 秒再重寄。",
    reset.HOURLY: "這個帳號 1 小時內已經寄了 5 次，請稍後再試，或找導師、系統管理員重設。",
    reset.WRONG: "驗證碼不正確或已過期。",
    reset.LOCKED: "驗證碼輸錯 5 次，這組已經作廢，請按「重新寄一組」。",
}


def _page(step, status=200, **context):
    return render_template("forgot_password.html", step=step, data=reset.state() or {},
                           minutes=reset.CODE_MINUTES, rules=password_policy.rules_text(), **context), status


def _error(result, wait=0):
    return ERRORS.get(result, "").format(wait=wait)


@password_reset_bp.get("/forgot-password")
def start():
    return _page("account")


@password_reset_bp.post("/forgot-password")
def start_submit():
    username = request.form.get("username", "").strip()
    if not username:
        return _page("account", 400, error="請輸入帳號。")
    from app.routes.main import ACCOUNT_PATTERN, BAD_ACCOUNT   # 12-02：和登入頁同一條帳號規則
    if not ACCOUNT_PATTERN.fullmatch(username):
        return _page("account", 400, error=BAD_ACCOUNT)
    reset.clear()
    result, wait = reset.request_code(username, "school")
    if result != reset.OK:
        return _page("account", 429, error=_error(result, wait))
    return redirect(url_for("password_reset.code_page"))


@password_reset_bp.get("/forgot-password/code")
def code_page():
    if not reset.state():
        return redirect(url_for("password_reset.start"))
    return _page("code", sent=request.args.get("sent"))


@password_reset_bp.post("/forgot-password/code")
def code_submit():
    result = reset.verify_code(request.form.get("code", ""))
    if result == reset.START_OVER:
        return redirect(url_for("password_reset.start"))
    if result == reset.OK:
        return redirect(url_for("password_reset.new_password"))
    return _page("code", 400 if result == reset.WRONG else 429, error=_error(result))


@password_reset_bp.post("/forgot-password/resend")
def resend():
    data = reset.state()
    if not data:
        return redirect(url_for("password_reset.start"))
    result, wait = reset.request_code(data.get("u"), data.get("ch") or "school")
    if result != reset.OK:
        return _page("code", 429, error=_error(result, wait))
    return redirect(url_for("password_reset.code_page", sent="again"))


@password_reset_bp.get("/forgot-password/backup")
def backup_page():
    if not reset.state():
        return redirect(url_for("password_reset.start"))
    return _page("backup")


@password_reset_bp.post("/forgot-password/backup")
def backup_submit():
    data = reset.state()
    if not data:
        return redirect(url_for("password_reset.start"))
    result, wait = reset.request_code(data.get("u"), "backup")
    if result != reset.OK:
        return _page("backup", 429, error=_error(result, wait))
    return redirect(url_for("password_reset.code_page", sent="backup"))


@password_reset_bp.route("/forgot-password/new", methods=["GET", "POST"])
def new_password():
    user = reset.verified_user()
    if user is None:
        return _page("expired", 400)
    if request.method == "GET":
        return _page("new")
    problems = reset.set_new_password(user, request.form.get("new_password", ""),
                                      request.form.get("confirm_password", ""))
    if problems:
        return _page("new", 400, problems=problems)
    return _page("done")
