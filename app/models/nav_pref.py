"""學生自己的選單排列（2026-11-29 使用者：鉛筆功能，排法存資料庫，換電腦、換手機都一樣）。

每位使用者一筆；data 是 JSON 文字，內容由 app/services/nav_prefs.py 檢查與套用：
  sidebar_groups：側欄大類的順序（大類名稱）
  sidebar_items：{大類名稱: [網址, …]}，每一類底下項目的順序
  sidebar_hidden：[網址, …]，學生收起來不顯示的側欄項目
  tabs：手機底部列四格放哪四個功能（代號）、什麼順序
  bubbles：「我的檔案」泡泡的順序（名稱）
"""

from datetime import datetime, timezone

from app.extensions import db


# ┌ 資料表 user_nav_preferences：學生選單排列
# │ 存什麼：學生自訂側欄、手機底部列、我的檔案泡泡的順序與隱藏項目（2026-11-29）
# │ 現場要改的話：改欄位（新增、改長度、改預設值）要同時做「資料庫遷移」（migrations/），
# │   不能只改這個檔案；只想改畫面上的欄位名稱，去改畫面檔（app/templates/）就好。
# 功能 S-15｜資料表
class UserNavPreference(db.Model):
    __tablename__ = "user_nav_preferences"

    # 資料列唯一識別碼
    id = db.Column(db.Integer, primary_key=True)
    # 使用者識別碼
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, unique=True, index=True)
    # 選單排列設定（JSON）
    data = db.Column(db.Text, nullable=False, default="{}")
    # 最後更新時間
    updated_at = db.Column(db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc),
                           onupdate=lambda: datetime.now(timezone.utc))
