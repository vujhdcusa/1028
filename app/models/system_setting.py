from datetime import datetime, timezone

from app.extensions import db


# ┌ 資料表 system_settings：系統設定
# │ 存什麼：管理員可調整的系統功能開關與設定值
# │ 現場要改的話：改欄位（新增、改長度、改預設值）要同時做「資料庫遷移」（migrations/），
# │   不能只改這個檔案；只想改畫面上的欄位名稱，去改畫面檔（app/templates/）就好。
# 幾乎所有功能都會用到這張表（共 90 個功能），改欄位前一定要跑完整測試｜資料表
class SystemSetting(db.Model):
    """系統管理員可調整的全站設定（鍵／值），例如 OCR 用 CPU 或顯示卡辨識。"""

    __tablename__ = "system_settings"

    # 資料列唯一識別碼
    id = db.Column(db.Integer, primary_key=True)
    # 設定名稱
    key = db.Column(db.String(100), nullable=False, unique=True)
    # 設定值
    value = db.Column(db.String(255), nullable=False)
    # 最後修改人
    updated_by_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    # 最後更新時間
    updated_at = db.Column(db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc),
                           onupdate=lambda: datetime.now(timezone.utc))

    updated_by = db.relationship("User")
