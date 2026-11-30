"""身分組（2026-11-28）：管理員給或拿掉身分組；老師、科辦本人在身分組之間切換目前身分。"""
from flask import Blueprint, abort, flash, redirect, request, url_for

from app.extensions import db
from app.models import User
from app.routes.main import get_current_user, role_required
from app.services import identities

identity_bp = Blueprint("identity", __name__)

DASHBOARDS = {"teacher": "main.teacher_dashboard", "staff": "main.staff_dashboard"}


@identity_bp.app_context_processor
def inject_identity_choices():
    def identity_choices(user):
        """帳號選單用：有兩個以上身分組才回傳 [(role, 標籤, 是否目前身分)]。"""
        if not user or user.role not in identities.GRANTABLE:
            return []
        items = identities.available(user)
        if len(items) < 2:
            return []
        return [(role, identities.label(role, title), role == user.role) for role, title in items]

    def local_admin_quick():
        """伺服器電腦上直接開的展示站：管理員快速登入（公開網址一律沒有）。"""
        from flask import current_app
        from app.services import two_factor
        password = current_app.config.get("DEMO_ADMIN_QUICK_PASSWORD")
        if not password or current_app.config.get("FLASK_ENV") == "production" or not two_factor.direct_local_request():
            return None
        return {"role": "admin", "label": "管理員", "username": "admin", "password": password,
                "name": "管理員", "note": "只在本機顯示"}

    return {"identity_choices": identity_choices, "identity_rows": identities.available,
            "identity_label": identities.label, "local_admin_quick": local_admin_quick}


def _account(user_id):
    from app.services import staff_accounts
    account = db.session.get(User, user_id) or abort(404)
    staff_accounts.require_can_manage(get_current_user(), account)
    return account


def _back(account):
    return redirect(url_for("admin.accounts", uid=account.id) + f"#account-{account.id}")


@identity_bp.post("/admin/accounts/<int:user_id>/identities")
@role_required("admin")
def grant(user_id):
    account = _account(user_id)
    try:
        identities.grant(get_current_user(), account, request.form.get("role", ""),
                         request.form.get("job_title"), request.form.get("job_title_other", ""))
    except ValueError as error:
        db.session.rollback()
        abort(400, description=str(error))
    db.session.commit()
    flash(f"已幫 {account.display_name} 加上身分，對方可以從帳號選單切換。")  # 12-01 走查
    return _back(account)


@identity_bp.post("/admin/accounts/<int:user_id>/identities/<role>/remove")
@role_required("admin")
def revoke(user_id, role):
    account = _account(user_id)
    try:
        identities.revoke(get_current_user(), account, role)
    except ValueError as error:
        db.session.rollback()
        abort(400, description=str(error))
    db.session.commit()
    return _back(account)


@identity_bp.post("/account/identity")
@role_required("teacher", "staff")
def switch():
    user = get_current_user()
    role = request.form.get("role", "")
    try:
        identities.switch(user, role)
    except ValueError:
        db.session.rollback()
        abort(403)
    db.session.commit()
    return redirect(url_for(DASHBOARDS[user.role]))
