"""忘記密碼的信箱驗證碼（使用者 2026-12-02 定案，app/services/password_reset.py）。

一列＝寄出的一組 6 位數驗證碼。資料庫只存「加鹽的雜湊值」（salt＋HMAC-SHA256，鑰匙是 SECRET_KEY），不存原碼。
10 分鐘有效、用過一次（used_at）或輸錯 5 次、重寄新碼時作廢（revoked_at）。
寄給哪一種信箱只記 school／backup，不記信箱本身。
"""
from app.extensions import db


# ┌ 資料表 password_reset_codes：忘記密碼驗證碼
# │ 存什麼：忘記密碼時寄到學校信箱或備用信箱的 6 位數驗證碼，只存雜湊；10 分鐘失效、最多試 5 次
# │ 現場要改的話：改欄位（新增、改長度、改預設值）要同時做「資料庫遷移」（migrations/），
# │   不能只改這個檔案；只想改畫面上的欄位名稱，去改畫面檔（app/templates/）就好。
# 功能 C-31、C-32、C-33、C-34｜資料表
class PasswordResetCode(db.Model):
    __tablename__ = "password_reset_codes"

    # 資料列唯一識別碼
    id = db.Column(db.Integer, primary_key=True)
    # 要重設密碼的使用者
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    channel = db.Column(db.String(10), nullable=False)  # school：學校信箱；backup：已驗證的備用信箱
    # 雜湊用的隨機鹽值
    salt = db.Column(db.String(32), nullable=False)
    # 驗證碼雜湊值（不存明碼）
    code_hash = db.Column(db.String(64), nullable=False)
    # 已嘗試輸入次數
    attempts = db.Column(db.Integer, nullable=False, default=0, server_default="0")
    created_at = db.Column(db.DateTime, nullable=False, index=True)  # UTC，不帶時區
    # 失效時間
    expires_at = db.Column(db.DateTime, nullable=False)
    # 成功使用時間
    used_at = db.Column(db.DateTime, nullable=True)
    # 作廢時間（重寄新碼時舊碼作廢）
    revoked_at = db.Column(db.DateTime, nullable=True)
