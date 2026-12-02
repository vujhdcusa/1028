"""回報問題頁與管理員的使用者回報清單（2026-12-01）。說明見 app/services/feedback.py。"""
from flask import Blueprint, abort, flash, redirect, render_template, request, url_for

from app.routes.main import get_current_user, role_required
from app.services import feedback

feedback_bp = Blueprint("feedback", __name__)


def _safe_page(value):
    value = (value or "").strip()
    return value if value.startswith("/") and not value.startswith("//") and not value.startswith("/feedback") else ""


@feedback_bp.route("/feedback", methods=["GET", "POST"])
@role_required("student", "teacher", "staff", "admin")
def page():
    user = get_current_user()
    error = None
    sent = request.args.get("sent")
    form = {"category": "", "text": "", "page": _safe_page(request.args.get("from"))}
    if request.method == "POST":
        form = {"category": request.form.get("category", ""), "text": request.form.get("text", ""),
                "page": _safe_page(request.form.get("page"))}
        try:
            width = int(request.form.get("width") or 0) or None
        except ValueError:
            width = None
        try:
            report_id, mail = feedback.submit(user, form["category"], form["text"], form["page"], width,
                                              request.headers.get("User-Agent", ""))
            return redirect(url_for("feedback.page", sent=report_id, mail=mail, **({"from": form["page"]} if form["page"] else {})))
        except feedback.FeedbackError as exc:
            error = str(exc)
    return render_template("feedback.html", user=user, form=form, error=error, sent=sent, mail=request.args.get("mail"),
                           categories=feedback.CATEGORIES, mine=feedback.mine(user), has_recipient=bool(feedback.recipients())), \
        (400 if error else 200)


@feedback_bp.get("/admin/feedback")
@role_required("admin")
def admin_list():
    from app.services import filter_guard
    reports = feedback.all_reports()
    # 12-02 篩選連動：網址帶了不存在的狀態就改回全部並說明（原本無聲顯示 0 則）
    wanted, note = filter_guard.reconcile(request.args.get("status", "").strip()[:20], set(feedback.STATUSES), label="狀態")
    if note:
        flash(note, "warning")
    shown = [r for r in reports if not wanted or r["status"] == wanted]
    return render_template("admin_feedback.html", user=get_current_user(), reports=shown, total=len(reports),
                           statuses=feedback.STATUSES, wanted=wanted, role_names=feedback.ROLE_NAMES,
                           recipients=feedback.recipients(),
                           counts={s: sum(1 for r in reports if r["status"] == s) for s in feedback.STATUSES})


@feedback_bp.post("/admin/feedback/<int:report_id>/status")
@role_required("admin")
def admin_status(report_id):
    if not feedback.set_status(report_id, request.form.get("status", ""), get_current_user()):
        abort(400)
    return redirect(url_for("feedback.admin_list", status=request.args.get("status", "")) + f"#feedback-{report_id}")
