"""身分組（2026-11-28）：一個人可以有好幾種身分（例如導師兼代理主任），由管理員給。

`users.role`、`users.job_title` 是「目前身分」；這張表記「可以切換成哪些身分」。
只收 teacher 與 staff，管理員與學生不能當身分組（app/services/identities.py 檢查）。
"""
from datetime import datetime

from app.extensions import db


# ┌ 資料表 user_identities：使用者身分組
# │ 存什麼：一個帳號可以有的身分（例如導師兼代理主任），由管理員授與；帳號的 `role`、`job_title` 是目前切換到的身分（2026-11-28 新增）
# │ 現場要改的話：改欄位（新增、改長度、改預設值）要同時做「資料庫遷移」（migrations/），
# │   不能只改這個檔案；只想改畫面上的欄位名稱，去改畫面檔（app/templates/）就好。
# 功能 A-03、A-10、A-36、C-04、C-06、C-09、C-11、C-15、C-19、F-18、F-28、S-59｜資料表
# 功能 S-70、S-75、T-01、T-02、T-03、T-04、T-05、T-06、T-07、T-09、T-10、T-11｜資料表
# 功能 T-12、T-13、T-14、T-15、T-16、T-17、T-18、T-19、T-20、T-21、T-22、T-23｜資料表
class UserIdentity(db.Model):
    __tablename__ = "user_identities"
    __table_args__ = (db.UniqueConstraint("user_id", "role", name="uq_user_identity_role"),)

    # 資料列唯一識別碼
    id = db.Column(db.Integer, primary_key=True)
    # 使用者識別碼
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    # 身分角色
    role = db.Column(db.String(20), nullable=False)
    # 職稱
    job_title = db.Column(db.String(30), nullable=True)
    # 授與者識別碼
    granted_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    # 建立時間
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
