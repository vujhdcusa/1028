# 保存轉科帳號核對案件、目前狀態與歷次操作。
from datetime import datetime, timezone
from app.extensions import db

def now():
    return datetime.now(timezone.utc)

# ┌ 資料表 transfer_review_cases：轉科審查案件
# │ 存什麼：轉入學生的科目抵免審查案件
# │ 現場要改的話：改欄位（新增、改長度、改預設值）要同時做「資料庫遷移」（migrations/），
# │   不能只改這個檔案；只想改畫面上的欄位名稱，去改畫面檔（app/templates/）就好。
# 功能 A-42、F-17、F-29｜資料表
class TransferReviewCase(db.Model):
    __tablename__ = 'transfer_review_cases'
    # 資料列唯一識別碼
    id = db.Column(db.Integer, primary_key=True)
    # 學生使用者識別碼
    student_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    # 處理狀態
    status = db.Column(db.String(30), nullable=False)
    # 文件版本
    version = db.Column(db.Integer, nullable=False, default=1)
    # 未結案識別碼
    open_key = db.Column(db.Integer, unique=True, nullable=True)
    # 班級名稱
    class_name = db.Column(db.String(50), nullable=False)
    # 招生年度
    admission_year = db.Column(db.Integer, nullable=False)
    # 承辦科助
    assistant_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    # 審核主任
    chief_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    # 前一案件編號
    previous_case_id = db.Column(db.Integer, db.ForeignKey('transfer_review_cases.id'))
    # 建立時間
    created_at = db.Column(db.DateTime, default=now, nullable=False)
    student = db.relationship('User', foreign_keys=[student_id])

# ┌ 資料表 transfer_review_events：轉科審查歷程
# │ 存什麼：轉科審查案件每一步的處理紀錄
# │ 現場要改的話：改欄位（新增、改長度、改預設值）要同時做「資料庫遷移」（migrations/），
# │   不能只改這個檔案；只想改畫面上的欄位名稱，去改畫面檔（app/templates/）就好。
# 功能 A-42、F-29｜資料表
class TransferReviewEvent(db.Model):
    __tablename__ = 'transfer_review_events'
    # 資料列唯一識別碼
    id = db.Column(db.Integer, primary_key=True)
    # 案件編號
    case_id = db.Column(db.Integer, db.ForeignKey('transfer_review_cases.id'), nullable=False, index=True)
    # 操作人
    actor_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    # 操作動作
    action = db.Column(db.String(30), nullable=False)
    # 事由
    reason = db.Column(db.Text, nullable=False, default='')
    # 班級名稱
    class_name = db.Column(db.String(50), nullable=False)
    # 招生年度
    admission_year = db.Column(db.Integer, nullable=False)
    # 建立時間
    created_at = db.Column(db.DateTime, default=now, nullable=False)
    case = db.relationship('TransferReviewCase', backref=db.backref('events', order_by='TransferReviewEvent.id'))
    actor = db.relationship('User', foreign_keys=[actor_id])
