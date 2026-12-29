from datetime import datetime, timezone

from app.extensions import db


class DeveloperOverride(db.Model):
    """管理員確認後套用到頁面文字／顏色的可還原設定。"""

    __tablename__ = "developer_overrides"
    __table_args__ = (db.UniqueConstraint("path", "selector", name="uq_developer_override_target"),)

    id = db.Column(db.Integer, primary_key=True)
    path = db.Column(db.String(255), nullable=False, index=True)
    selector = db.Column(db.String(500), nullable=False)
    replacement_text = db.Column(db.String(80), nullable=True)
    text_color = db.Column(db.String(7), nullable=True)
    active = db.Column(db.Boolean, nullable=False, default=True, server_default=db.true())
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    updated_at = db.Column(db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc),
                           onupdate=lambda: datetime.now(timezone.utc))

    created_by = db.relationship("User")
