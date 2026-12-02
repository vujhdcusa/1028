from datetime import datetime, timezone

from app.extensions import db


# ┌ 資料表 school_award_records：學校獎懲紀錄
# │ 存什麼：從學校系統匯入的獎懲紀錄
# │ 現場要改的話：改欄位（新增、改長度、改預設值）要同時做「資料庫遷移」（migrations/），
# │   不能只改這個檔案；只想改畫面上的欄位名稱，去改畫面檔（app/templates/）就好。
# 功能 F-04、F-09、F-17、F-19、F-20、S-07、S-08、S-15、S-18、S-42｜資料表
class SchoolAwardRecord(db.Model):
    """學校獎懲記錄的每一列（獎勵與懲處都存）。

    獎勵確認後會另外建一筆「活動與經歷」（portfolio_id 指向它）；懲處只存在這裡，
    不會進活動與經歷。record_key 是同一列的指紋，用來避免重複匯入，
    學生刪掉已匯入的經歷後再匯入一次也不會冒回來。
    """

    __tablename__ = "school_award_records"
    __table_args__ = (db.UniqueConstraint("student_id", "record_key", name="uq_school_award_student_key"),)

    # 資料列唯一識別碼
    id = db.Column(db.Integer, primary_key=True)
    # 學生使用者識別碼
    student_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    # 來源文件識別碼
    source_document_id = db.Column(db.Integer, db.ForeignKey("source_documents.id"), nullable=True)
    # 成果識別碼
    portfolio_id = db.Column(db.Integer, db.ForeignKey("portfolios.id"), nullable=True)
    # 紀錄識別碼
    record_key = db.Column(db.String(64), nullable=False)
    record_type = db.Column(db.String(20), nullable=False)  # reward 獎勵／punishment 懲處
    # 日期
    date = db.Column(db.String(20), nullable=True)
    name = db.Column(db.String(20), nullable=True)  # 嘉獎、小功、警告……
    # 累計次數
    count = db.Column(db.Integer, nullable=True)
    # 事由
    reason = db.Column(db.Text, nullable=False)
    revoked = db.Column(db.String(50), nullable=False, default="", server_default="")  # 銷過欄原文，空字串表示未銷過
    school_year = db.Column(db.Integer, nullable=True)  # 學年度，寫民國年（例如 114）
    # 學期
    semester = db.Column(db.Integer, nullable=True)
    # 建立時間
    created_at = db.Column(db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))
