"""學期回顧草稿頁：導師看自己班（/teacher/term-review），科主任看全科（/staff/term-review）。"""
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
                           min_ai=service.MIN_AI_GROUP,
                           generate_url=url_for("term_review.teacher_generate" if user.role == "teacher"
                                                else "term_review.chief_generate"),
                           nav_active="學期回顧")


@term_review_bp.get("/teacher/term-review")
@role_required("teacher")
def teacher_page():
    from app.services import teacher_permissions
    teacher_permissions.require(get_current_user(), "term_review")
    return _page(_viewer())


@term_review_bp.get("/staff/term-review")
@role_required("staff")
def chief_page():
    return _page(_viewer())


def _generate():
    user = _viewer()
    review = service.generate(user)
    flash("已產生學期回顧草稿（規則產生）。" if review.mode == "rule" else "已產生學期回顧草稿（AI 輔助）。")
    return redirect(_home(user, id=review.id))


@term_review_bp.post("/teacher/term-review/generate")
@role_required("teacher")
def teacher_generate():
    from app.services import teacher_permissions
    teacher_permissions.require(get_current_user(), "term_review")
    return _generate()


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


@term_review_bp.post("/teacher/term-review/suggestions/<int:suggestion_id>")
@role_required("teacher")
def teacher_decide(suggestion_id):
    from app.services import teacher_permissions
    teacher_permissions.require(get_current_user(), "term_review")
    return _decide(suggestion_id)


@term_review_bp.post("/staff/term-review/suggestions/<int:suggestion_id>")
@role_required("staff")
def chief_decide(suggestion_id):
    return _decide(suggestion_id)
