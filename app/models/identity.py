"""身分組（2026-11-28）：一個人可以有好幾種身分（例如導師兼代理主任），由管理員給。

`users.role`、`users.job_title` 是「目前身分」；這張表記「可以切換成哪些身分」。
只收 teacher 與 staff，管理員與學生不能當身分組（app/services/identities.py 檢查）。
"""
from datetime import datetime

from app.extensions import db


class UserIdentity(db.Model):
    __tablename__ = "user_identities"
    __table_args__ = (db.UniqueConstraint("user_id", "role", name="uq_user_identity_role"),)

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    role = db.Column(db.String(20), nullable=False)
    job_title = db.Column(db.String(30), nullable=True)
    granted_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
