# 記錄代理工作及其執行結果，供工作追蹤。
from datetime import datetime, timezone

from app.extensions import db


# ┌ 資料表 agent_tasks：AI 代理工作
# │ 存什麼：存放AI 代理工作資料
# │ 現場要改的話：改欄位（新增、改長度、改預設值）要同時做「資料庫遷移」（migrations/），
# │   不能只改這個檔案；只想改畫面上的欄位名稱，去改畫面檔（app/templates/）就好。
# 功能 A-07、A-36、C-06、S-01、S-02、S-03、S-04、S-53、S-54｜資料表
class AgentTask(db.Model):
    __tablename__ = "agent_tasks"

    # 資料列唯一識別碼
    id = db.Column(db.Integer, primary_key=True)
    # 工作任務類型
    task_type = db.Column(db.String(50), nullable=False, index=True)
    # 提出任務者的使用者識別碼
    requester_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    # 目標資料類型（多型參照）
    target_type = db.Column(db.String(50), nullable=True)
    # 目標資料識別碼（多型參照）
    target_id = db.Column(db.Integer, nullable=True)
    # 處理狀態
    status = db.Column(db.String(20), nullable=False, default="pending", index=True)
    # 錯誤訊息
    error_message = db.Column(db.Text, nullable=True)
    # 工作結果（JSON 格式）
    result_json = db.Column(db.JSON, nullable=True)
    # 工作開始時間
    started_at = db.Column(db.DateTime, nullable=True)
    # 工作完成時間
    finished_at = db.Column(db.DateTime, nullable=True)
    # 建立時間
    created_at = db.Column(
        db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc)
    )

    requester = db.relationship("User", back_populates="agent_tasks")
