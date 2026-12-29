from datetime import datetime, timezone

from app.extensions import db


# ┌ 資料表 audit_logs：操作稽核紀錄
# │ 存什麼：存放操作稽核紀錄資料
# │ 現場要改的話：改欄位（新增、改長度、改預設值）要同時做「資料庫遷移」（migrations/），
# │   不能只改這個檔案；只想改畫面上的欄位名稱，去改畫面檔（app/templates/）就好。
# 幾乎所有功能都會用到這張表（共 95 個功能），改欄位前一定要跑完整測試｜資料表
class AuditLog(db.Model):
    __tablename__ = "audit_logs"

    # SQLite 只有 INTEGER 主鍵會自動編號；MySQL 仍是 BIGINT
    id = db.Column(db.BigInteger().with_variant(db.Integer, "sqlite"), primary_key=True)
    # 使用者識別碼
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    # 操作動作
    action = db.Column(db.String(100), nullable=False, index=True)
    # 目標資料類型（多型參照）
    target_type = db.Column(db.String(50), nullable=True)
    # 目標資料識別碼（多型參照）
    target_id = db.Column(db.Integer, nullable=True)
    # 來源 IP 位址
    ip_address = db.Column(db.String(45), nullable=True)
    # 操作詳細資料 JSON
    detail_json = db.Column(db.JSON, nullable=True)
    # 建立時間
    created_at = db.Column(
        db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc)
    )

    user = db.relationship("User", back_populates="audit_logs")
