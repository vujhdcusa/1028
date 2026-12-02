"""公告（UC-25）。資料表做成通用的；2026-11 第一版畫面只做二技公告（kind="admission"）。

status：draft（草稿，只有管理員看得到）／published（已發布）／withdrawn（已下架）。
公告不能刪除，只能下架，並記下是誰、何時（10-10 使用者決定）。
"""
from datetime import datetime, timezone

from app.extensions import db


def _utcnow():
    return datetime.now(timezone.utc)


# ┌ 資料表 announcements：公告
# │ 存什麼：存放科辦、導師發布的公告與活動訊息
# │ 現場要改的話：改欄位（新增、改長度、改預設值）要同時做「資料庫遷移」（migrations/），
# │   不能只改這個檔案；只想改畫面上的欄位名稱，去改畫面檔（app/templates/）就好。
# 功能 A-07、A-31、A-32、A-33、C-03、C-04、C-05、C-07、C-19、F-01、F-02、F-03｜資料表
# 功能 S-50、S-51｜資料表
class Announcement(db.Model):
    __tablename__ = "announcements"

    # 資料列唯一識別碼
    id = db.Column(db.Integer, primary_key=True)
    # 種類
    kind = db.Column(db.String(20), nullable=False, default="admission", index=True)
    # 成果或項目標題
    title = db.Column(db.String(200), nullable=False)
    # 正文內容
    body = db.Column(db.Text, nullable=False, default="")
    # 發布對象
    audience = db.Column(db.String(60), nullable=False, default="student,teacher,staff")
    # 招生管道
    channel = db.Column(db.String(30), nullable=True)
    # 招生年度
    admission_year = db.Column(db.Integer, nullable=True)
    # 2026-11-27 校內公告（kind="dept"，主任、副主任、科助發布）可附日期：發布後出現在對象角色的行事曆
    event_start = db.Column(db.Date, nullable=True)
    # 活動結束
    event_end = db.Column(db.Date, nullable=True)
    # 處理狀態
    status = db.Column(db.String(20), nullable=False, default="draft", index=True)
    # 建立人
    created_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    # 發布者的使用者識別碼
    published_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    # 發布時間
    published_at = db.Column(db.DateTime, nullable=True)
    # 撤回人
    withdrawn_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    # 撤回時間
    withdrawn_at = db.Column(db.DateTime, nullable=True)
    # 建立時間
    created_at = db.Column(db.DateTime, nullable=False, default=_utcnow)

    @property
    def audience_roles(self):
        return {role.strip() for role in (self.audience or "").split(",") if role.strip()}


# ┌ 資料表 announcement_reads：公告已讀紀錄
# │ 存什麼：記錄哪位使用者在什麼時候讀過哪則公告
# │ 現場要改的話：改欄位（新增、改長度、改預設值）要同時做「資料庫遷移」（migrations/），
# │   不能只改這個檔案；只想改畫面上的欄位名稱，去改畫面檔（app/templates/）就好。
# 功能 C-03、C-04｜資料表
class AnnouncementRead(db.Model):
    __tablename__ = "announcement_reads"
    __table_args__ = (db.UniqueConstraint("announcement_id", "user_id", name="uq_announcement_read"),)

    # 資料列唯一識別碼
    id = db.Column(db.Integer, primary_key=True)
    # 公告編號
    announcement_id = db.Column(db.Integer, db.ForeignKey("announcements.id"), nullable=False, index=True)
    # 使用者識別碼
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    # 讀取時間
    read_at = db.Column(db.DateTime, nullable=False, default=_utcnow)
