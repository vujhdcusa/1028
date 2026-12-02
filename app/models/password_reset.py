"""忘記密碼的信箱驗證碼（使用者 2026-12-02 定案，app/services/password_reset.py）。

一列＝寄出的一組 6 位數驗證碼。資料庫只存「加鹽的雜湊值」（salt＋HMAC-SHA256，鑰匙是 SECRET_KEY），不存原碼。
10 分鐘有效、用過一次（used_at）或輸錯 5 次、重寄新碼時作廢（revoked_at）。
寄給哪一種信箱只記 school／backup，不記信箱本身。
"""
from app.extensions import db


class PasswordResetCode(db.Model):
    __tablename__ = "password_reset_codes"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    channel = db.Column(db.String(10), nullable=False)  # school：學校信箱；backup：已驗證的備用信箱
    salt = db.Column(db.String(32), nullable=False)
    code_hash = db.Column(db.String(64), nullable=False)
    attempts = db.Column(db.Integer, nullable=False, default=0, server_default="0")
    created_at = db.Column(db.DateTime, nullable=False, index=True)  # UTC，不帶時區
    expires_at = db.Column(db.DateTime, nullable=False)
    used_at = db.Column(db.DateTime, nullable=True)
    revoked_at = db.Column(db.DateTime, nullable=True)
