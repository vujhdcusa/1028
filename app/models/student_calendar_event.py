from datetime import datetime, timezone

from app.extensions import db


# ┌ 資料表 student_calendar_events：學生行事曆
# │ 存什麼：學生自己的行事曆與匯入的重要日期
# │ 現場要改的話：改欄位（新增、改長度、改預設值）要同時做「資料庫遷移」（migrations/），
# │   不能只改這個檔案；只想改畫面上的欄位名稱，去改畫面檔（app/templates/）就好。
# 功能 C-07、S-50、S-51｜資料表
class StudentCalendarEvent(db.Model):
    """學生自己新增的行事曆行程。只有本人看得到，不進 ICS 訂閱，也不送外部 AI。"""
    __tablename__ = "student_calendar_events"

    # 資料列唯一識別碼
    id = db.Column(db.Integer, primary_key=True)
    # 行事曆識別碼
    uid = db.Column(db.String(32), nullable=False, unique=True)
    # 學生使用者識別碼
    student_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    # 成果或項目標題
    title = db.Column(db.String(120), nullable=False)
    # 資料類別
    category = db.Column(db.String(16), nullable=False)
    color = db.Column(db.String(12), nullable=True)  # 空值＝用分類預設色
    target_id = db.Column(db.Integer, nullable=True, index=True)  # 「目標校系日期」所屬的 student_targets.id（不設外鍵，移除目標校系後日期仍保留）
    # 日期
    day = db.Column(db.Date, nullable=False)
    end_day = db.Column(db.Date, nullable=True)  # 空值＝單日
    # 開始時間
    start_time = db.Column(db.Time, nullable=True)
    # 結束時間
    end_time = db.Column(db.Time, nullable=True)
    # 補充備註
    note = db.Column(db.String(500), nullable=True)
    source_url = db.Column(db.String(500), nullable=True)  # 各校日期的出處網址（選填）
    source_page = db.Column(db.Integer, nullable=True)  # 出處在簡章 PDF 的頁碼（選填）
    # 建立時間
    created_at = db.Column(db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))
