from datetime import datetime, timezone

from app.extensions import db


def _now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


# ┌ 資料表 term_reviews：學期回顧
# │ 存什麼：每學期對班級或學生資料的統計回顧
# │ 現場要改的話：改欄位（新增、改長度、改預設值）要同時做「資料庫遷移」（migrations/），
# │   不能只改這個檔案；只想改畫面上的欄位名稱，去改畫面檔（app/templates/）就好。
# 功能 C-07、F-28、T-23｜資料表
class TermReview(db.Model):
    """學期回顧草稿：只存匿名彙總數字與文字，不存任何學生姓名、學號或缺曠明細。保留歷史，不提供實體刪除。"""
    __tablename__ = "term_reviews"

    # 資料列唯一識別碼
    id = db.Column(db.Integer, primary_key=True)
    scope_key = db.Column(db.String(40), nullable=False, index=True)   # teacher:<導師編號> 或 dept
    # 範圍名稱
    scope_label = db.Column(db.String(120), nullable=False)
    # 學期
    term_label = db.Column(db.String(40), nullable=False)
    # 建立人
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    mode = db.Column(db.String(8), nullable=False)                      # ai 或 rule
    # AI 服務供應者
    provider = db.Column(db.String(30), nullable=True)
    # 統計結果
    stats_json = db.Column(db.JSON, nullable=False)
    # 產出內容 JSON
    content_json = db.Column(db.JSON, nullable=False)
    # 執行紀錄
    run_log_json = db.Column(db.JSON, nullable=False)
    # 建立時間
    created_at = db.Column(db.DateTime, nullable=False, default=_now)

    suggestions = db.relationship("TermReviewSuggestion", backref="review", order_by="TermReviewSuggestion.position",
                                  cascade="all, delete-orphan")


# ┌ 資料表 term_review_suggestions：學期回顧建議
# │ 存什麼：學期回顧產生的建議事項與處理結果
# │ 現場要改的話：改欄位（新增、改長度、改預設值）要同時做「資料庫遷移」（migrations/），
# │   不能只改這個檔案；只想改畫面上的欄位名稱，去改畫面檔（app/templates/）就好。
# 功能 C-07、F-28、T-23｜資料表
class TermReviewSuggestion(db.Model):
    """一條改善建議：選了負責人與期限、按「確認成立」才生效；「不採用」也留下紀錄。"""
    __tablename__ = "term_review_suggestions"

    # 資料列唯一識別碼
    id = db.Column(db.Integer, primary_key=True)
    # 學期回顧編號
    review_id = db.Column(db.Integer, db.ForeignKey("term_reviews.id"), nullable=False, index=True)
    # 排序
    position = db.Column(db.Integer, nullable=False, default=0)
    # 內容
    text = db.Column(db.String(300), nullable=False)
    # 事由
    reason = db.Column(db.String(300), nullable=False, default="")
    status = db.Column(db.String(12), nullable=False, default="pending")  # pending / confirmed / rejected
    # 擁有者識別碼
    owner_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    # 期限
    due_date = db.Column(db.Date, nullable=True)
    # 決定人
    decided_by_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    # 決定時間
    decided_at = db.Column(db.DateTime, nullable=True)

    owner = db.relationship("User", foreign_keys=[owner_id])
