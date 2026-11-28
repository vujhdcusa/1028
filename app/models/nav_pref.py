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


class UserNavPreference(db.Model):
    __tablename__ = "user_nav_preferences"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, unique=True, index=True)
    data = db.Column(db.Text, nullable=False, default="{}")
    updated_at = db.Column(db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc),
                           onupdate=lambda: datetime.now(timezone.utc))
