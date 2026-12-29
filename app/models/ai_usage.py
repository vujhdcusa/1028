"""學校 AI 金鑰的每日用量：每位學生每天最多幾次（規格 10.1 A、10.3-6）。"""

from app.extensions import db


# ┌ 資料表 ai_daily_usage：AI 每日用量
# │ 存什麼：存放AI 每日用量資料
# │ 現場要改的話：改欄位（新增、改長度、改預設值）要同時做「資料庫遷移」（migrations/），
# │   不能只改這個檔案；只想改畫面上的欄位名稱，去改畫面檔（app/templates/）就好。
# 功能 A-16、A-22、S-06、S-53、S-66、S-67、S-69｜資料表
class AiDailyUsage(db.Model):
    """一位使用者某一天、用某種金鑰呼叫 AI 的次數。

    key_kind：school（學校金鑰）。學生自己的金鑰不計次，所以目前只有 school。
    """

    __tablename__ = "ai_daily_usage"
    __table_args__ = (db.UniqueConstraint("user_id", "usage_date", "key_kind", name="uq_ai_daily_usage"),)

    # 資料列唯一識別碼
    id = db.Column(db.Integer, primary_key=True)
    # 使用者識別碼
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    # 用量統計日期
    usage_date = db.Column(db.Date, nullable=False)
    # 金鑰類別
    key_kind = db.Column(db.String(20), nullable=False, default="school")
    # 累計次數
    count = db.Column(db.Integer, nullable=False, default=0)
