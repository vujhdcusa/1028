from datetime import datetime, timezone

from app.extensions import db


def utcnow():
    return datetime.now(timezone.utc)


# ┌ 資料表 transfer_credit_records：轉學生抵免進度紀錄
# │ 存什麼：存放轉學生抵免進度紀錄資料
# │ 現場要改的話：改欄位（新增、改長度、改預設值）要同時做「資料庫遷移」（migrations/），
# │   不能只改這個檔案；只想改畫面上的欄位名稱，去改畫面檔（app/templates/）就好。
# 功能 A-42、C-11、C-15、F-17、F-19、F-20、F-22、F-23、F-24、F-25、F-28、S-22｜資料表
# 功能 S-75、T-02、T-03、T-04、T-05、T-06、T-07、T-09、T-10、T-12、T-23｜資料表
class TransferCreditRecord(db.Model):
    """轉學生自行維護的抵免進度；不代表學校正式審核結果。"""

    __tablename__ = "transfer_credit_records"

    # 資料列唯一識別碼
    id = db.Column(db.Integer, primary_key=True)
    # 學生使用者識別碼
    student_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, unique=True, index=True)
    # 處理狀態
    status = db.Column(db.String(30), nullable=False, default="not_started")
    # 送件日期
    submitted_on = db.Column(db.Date, nullable=True)
    # 尚待補交的文件
    missing_documents = db.Column(db.String(1000), nullable=False, default="")
    # 補充備註
    note = db.Column(db.String(2000), nullable=False, default="")
    # 教師是否確認
    teacher_confirmed = db.Column(db.Boolean, nullable=False, default=False)
    # 教師使用者識別碼
    teacher_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    # 教師確認時間
    teacher_confirmed_at = db.Column(db.DateTime, nullable=True)
    # 建立時間
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    # 最後更新時間
    updated_at = db.Column(db.DateTime, nullable=False, default=utcnow, onupdate=utcnow)

    student = db.relationship("User", foreign_keys=[student_id])
    teacher = db.relationship("User", foreign_keys=[teacher_id])
