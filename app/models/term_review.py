from datetime import datetime, timezone

from app.extensions import db


def _now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


class TermReview(db.Model):
    """學期回顧草稿：只存匿名彙總數字與文字，不存任何學生姓名、學號或缺曠明細。保留歷史，不提供實體刪除。"""
    __tablename__ = "term_reviews"

    id = db.Column(db.Integer, primary_key=True)
    scope_key = db.Column(db.String(40), nullable=False, index=True)   # teacher:<導師編號> 或 dept
    scope_label = db.Column(db.String(120), nullable=False)
    term_label = db.Column(db.String(40), nullable=False)
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    mode = db.Column(db.String(8), nullable=False)                      # ai 或 rule
    provider = db.Column(db.String(30), nullable=True)
    stats_json = db.Column(db.JSON, nullable=False)
    content_json = db.Column(db.JSON, nullable=False)
    run_log_json = db.Column(db.JSON, nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=_now)

    suggestions = db.relationship("TermReviewSuggestion", backref="review", order_by="TermReviewSuggestion.position",
                                  cascade="all, delete-orphan")


class TermReviewSuggestion(db.Model):
    """一條改善建議：選了負責人與期限、按「確認成立」才生效；「不採用」也留下紀錄。"""
    __tablename__ = "term_review_suggestions"

    id = db.Column(db.Integer, primary_key=True)
    review_id = db.Column(db.Integer, db.ForeignKey("term_reviews.id"), nullable=False, index=True)
    position = db.Column(db.Integer, nullable=False, default=0)
    text = db.Column(db.String(300), nullable=False)
    reason = db.Column(db.String(300), nullable=False, default="")
    status = db.Column(db.String(12), nullable=False, default="pending")  # pending / confirmed / rejected
    owner_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    due_date = db.Column(db.Date, nullable=True)
    decided_by_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    decided_at = db.Column(db.DateTime, nullable=True)

    owner = db.relationship("User", foreign_keys=[owner_id])
